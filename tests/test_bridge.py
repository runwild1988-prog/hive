import json,sys,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import bridge,hivedot,enrollment
import board_fixture
from contextlib import closing

class Bridge(unittest.TestCase):
    def setUp(self):
        self.fixture=board_fixture.Board();self.fixture.setUp()
        self.state=tempfile.TemporaryDirectory();self.path=Path(self.state.name)
        self.patch=patch.object(hivedot,'STATE',self.path);self.patch.start()
        with closing(sqlite3.connect(self.path/'hive.db')) as db, db:
            hivedot.prepare(db)
            hivedot.save(db,'Example','notes','note/one','1','A reusable mesh tool made in Blender')
            hivedot.save(db,'Example','Installed software','Blender','1','3D modelling tool')
    def tearDown(self):self.patch.stop();self.state.cleanup();self.fixture.tearDown()
    def test_discovery_read_does_not_ack(self):
        self.fixture.message(1)
        result=bridge.handle(dict(op='room',action='history',room='test'))
        self.assertEqual(len(result),1)
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM receipts').fetchone()[0],0)
    def test_public_shell_cannot_borrow_profile(self):
        bridge.handle(dict(op='room',action='post',room='test',value='Hello',profile=str(self.fixture.path/'profile.json'),request='one'))
        self.assertEqual(self.fixture.db.execute('SELECT sender FROM messages').fetchone()[0],'owner')
    def test_unsupported_commands_rejected(self):
        with self.assertRaises(ValueError):bridge.handle(dict(op='room',action='init'))
        with self.assertRaises(ValueError):bridge.handle(dict(op='shell',command='whoami'))
    def test_bee_cannot_be_launched(self):
        with self.assertRaisesRegex(ValueError,'not part'):bridge.handle(dict(op='worker-run',name='bee-health'))
    def test_worker_catalog_excludes_bee(self):
        result=bridge.handle(dict(op='workers'))
        self.assertNotIn('bee-health',[r['name'] for r in result['catalog']])
    def test_search_and_read_document(self):
        result=bridge.handle(dict(op='knowledge',query='mesh'))
        self.assertTrue(any(r['ref']=='note/one' for r in result))
        self.assertIn('Blender',bridge.handle(dict(op='document',ref='note/one'))['body'])
    def test_search_malformed_fts_is_safe(self):
        self.assertIsInstance(bridge.handle(dict(op='knowledge',query='" OR * )')),list)
    def test_missing_document_is_explicit(self):
        with self.assertRaises(ValueError):bridge.handle(dict(op='document',ref='absent'))
    def guide_with(self,status,uses=True,**data):
        ready=dict(ready=True,problem='',ais=[dict(name='Claude',found=True)])
        with patch.object(bridge,'setup_status',return_value=ready),patch.object(bridge,'claude_status',return_value=status) as asked,patch.object(bridge,'uses_claude',return_value=uses):
            tips=bridge.guide(data or dict(home=True))
        self.asked=asked.call_count
        return tips
    def hold_a_wake(self):
        import health
        self.fixture.job('queued',0)
        with self.fixture.db:self.fixture.db.execute("UPDATE deliveries SET detail=?",(health.SIGN_IN,))
    def test_guide_offers_the_sign_in_when_claude_is_signed_out(self):
        self.hold_a_wake()
        for tips in (self.guide_with(dict(loggedIn=False)),self.guide_with(dict(loggedIn=False),room='test')):
            tip=next(t for t in tips if t['title']=='Claude is signed out on this computer')
            self.assertEqual((tip['level'],tip['go'],tip['label']),('problem','sign-in-claude','Sign in to Claude'))
            self.assertIn('1 request to Claude chats is waiting. It is sent by itself once you are signed in.',tip['detail'])
            self.assertFalse([t for t in tips[:tips.index(tip)] if t['level']!='problem'])    # among the problems, which Home shows first
        # A request that is held back is not described as delivered and being worked on.
        self.assertFalse([t for t in self.guide_with(dict(loggedIn=False),room='test') if t['title'].startswith('Working')])
    def test_guide_says_so_once_signed_in_again(self):
        self.hold_a_wake()
        tip=next(t for t in self.guide_with(dict(loggedIn=True)) if t['title'].startswith('Claude'))
        self.assertEqual((tip['title'],tip['level'],tip['go']),('Claude is signed in again','tip',None))
        self.assertIn('sent by itself within about a minute',tip['detail'])
    def test_guide_offers_the_sign_in_before_anything_waits(self):
        tip=next(t for t in self.guide_with(dict(loggedIn=False)) if t['title'].startswith('Claude'))
        self.assertEqual((tip['title'],tip['level'],tip['go']),('Claude is signed out on this computer','tip','sign-in-claude'))
    def test_guide_warns_in_the_last_days_of_the_sign_in(self):
        import time,datetime
        at=lambda days:datetime.datetime.fromtimestamp(time.time()+days*86400+600,datetime.timezone.utc).isoformat().replace('+00:00','Z')
        tip=next(t for t in self.guide_with(dict(loggedIn=True,loginExpiresAt=at(2))) if t['title'].startswith('Claude'))
        self.assertEqual((tip['title'],tip['level'],tip['go'],tip['label']),('Claude sign-in ends in 2 days','tip','sign-in-claude','Sign in to Claude'))
        self.assertFalse([t for t in self.guide_with(dict(loggedIn=True,loginExpiresAt=at(20))) if t['title'].startswith('Claude')])
        self.assertFalse([t for t in self.guide_with(dict(loggedIn=True)) if t['title'].startswith('Claude')])
    def test_guide_leaves_claude_alone_when_no_project_uses_it(self):
        self.assertFalse([t for t in self.guide_with(dict(loggedIn=False),uses=False) if t['title'].startswith('Claude')])
        self.assertEqual(self.asked,0)
    def test_board_knows_whether_a_project_uses_claude(self):
        with patch.object(bridge,'stores',return_value=dict(board=(self.fixture.path/'room.db',()))):
            self.assertFalse(bridge.uses_claude())           # the fixture's one chat is a Codex chat
            with self.fixture.db:self.fixture.db.execute("UPDATE routes SET provider='claude'")
            self.assertTrue(bridge.uses_claude())
        with patch.object(bridge,'stores',return_value=dict(board=(self.fixture.path/'absent.db',()))):
            self.assertFalse(bridge.uses_claude())
    def test_sign_in_opens_a_terminal_on_the_assistants_own_sign_in(self):
        here={'claude':'/usr/bin/claude','foot':'/usr/bin/foot'}
        with patch.object(bridge.shutil,'which',side_effect=here.get),patch.object(bridge.subprocess,'Popen') as window:
            result=bridge.handle(dict(op='sign-in',provider='claude'))
        self.assertEqual(result,dict(started=True,name='Claude',command='claude auth login'))
        command=window.call_args.args[0]
        self.assertEqual(command[:3],['/usr/bin/foot','sh','-c'])
        self.assertTrue(command[3].startswith('/usr/bin/claude auth login; '))
        # Detached and silent: the app is never left waiting on the window.
        self.assertTrue(window.call_args.kwargs['start_new_session'])
        self.assertEqual(window.call_args.kwargs['stdout'],bridge.subprocess.DEVNULL)
    def test_sign_in_says_what_to_type_when_it_cannot_open_a_window(self):
        with patch.object(bridge.shutil,'which',side_effect={'claude':'/usr/bin/claude'}.get),patch.object(bridge.subprocess,'Popen') as window:
            with self.assertRaisesRegex(ValueError,'run: claude auth login'):bridge.handle(dict(op='sign-in',provider='claude'))
        window.assert_not_called()
        with patch.object(bridge.shutil,'which',return_value=None):
            with self.assertRaisesRegex(ValueError,'Claude is not installed'):bridge.handle(dict(op='sign-in',provider='claude'))
        with self.assertRaisesRegex(ValueError,'cannot open the sign-in'):bridge.handle(dict(op='sign-in',provider='rm -rf'))
    def test_tools_browse(self):
        result=bridge.handle(dict(op='knowledge',tools=True))
        self.assertEqual(result[0]['title'],'Blender')
    def test_room_reads_do_not_import_hivedot(self):
        import builtins
        original=builtins.__import__
        def guard(name,*args,**kwargs):
            if name=='hivedot':raise ImportError('HiveDot temporarily unavailable')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=guard):
            self.assertIn('rooms',bridge.handle(dict(op='room',action='summary')))
    def test_attachment_shared_through_existing_store(self):
        file=self.fixture.path/'hello.txt';file.write_text('Shared evidence')
        bridge.handle(dict(op='room',action='post',room='test',value='Evidence',attach=[str(file)],request='file-one'))
        history=bridge.handle(dict(op='room',action='history',room='test'))
        self.assertEqual(history[0]['attachments'][0]['name'],'hello.txt')
    def test_enrollment_preserves_other_settings_and_is_idempotent(self):
        config=self.path/'sources.json';original=[dict(name='Unrelated',folder='/tmp/other',custom='preserve')];config.write_text(json.dumps(original))
        self.assertTrue(enrollment.enroll(config,self.fixture.path/'room.db','test','Test'))
        self.assertFalse(enrollment.enroll(config,self.fixture.path/'room.db','test','Test'))
        result=json.loads(config.read_text());self.assertEqual(result[0],original[0]);self.assertEqual(len(result),2)
    def test_note_saved_to_existing_index(self):
        saved=bridge.handle(dict(op='note',project='Example',text='Verified reusable tool',evidence='/tmp/proof'))
        self.assertIn('Verified reusable tool',bridge.handle(dict(op='document',ref=saved['ref']))['body'])
    def test_post_idempotency_reuses_room_contract(self):
        request=dict(op='room',action='post',room='test',value='One task',request='same')
        self.assertEqual(bridge.handle(request)['id'],bridge.handle(request)['id'])
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM deliveries').fetchone()[0],1)
    def test_older_messages_search_and_group_read(self):
        for n in range(1,41):self.fixture.message(n)
        self.fixture.db.execute("UPDATE messages SET sender='a',body='calibrate the 100% fan curve' WHERE id=7");self.fixture.db.commit()
        latest=bridge.handle(dict(op='room',action='history',room='test'))
        self.assertEqual((latest[0]['id'],latest[-1]['id']),(11,40))
        older=bridge.handle(dict(op='room',action='history',room='test',before=latest[0]['id']))
        self.assertEqual((older[0]['id'],older[-1]['id']),(1,10))
        self.assertEqual([m['id'] for m in bridge.handle(dict(op='room',action='search',room='test',value='fan 100%'))],[7])
        self.assertEqual(bridge.handle(dict(op='room',action='search',room='test',value='100_')),[])
        self.assertEqual(bridge.handle(dict(op='room',action='mark-room',room='test'))['marked'],1)
        self.assertEqual(bridge.handle(dict(op='room',action='summary'))['total'],0)
    def test_group_name_resolves_to_its_knowledge_project(self):
        config=self.path/'sources.json';config.write_text(json.dumps([dict(name='Board',project='Example',database='x',room='test')]))
        with patch.object(hivedot,'CONFIG',config):
            self.assertEqual(bridge.handle(dict(op='context'))['projects'],{'test':'Example'})
            saved=bridge.handle(dict(op='note',room='test',text='Filed under the project, not the group name'))
            self.assertEqual(bridge.handle(dict(op='document',ref=saved['ref']))['project'],'Example')
            with closing(sqlite3.connect(self.path/'hive.db')) as db, db:
                hivedot.save(db,'Other','notes','note/other','1','A reusable mesh tool elsewhere')
            everywhere=bridge.handle(dict(op='knowledge',query='mesh tool',room='test'))
            self.assertEqual(everywhere[0]['project'],'Example');self.assertIn('note/other',[r['ref'] for r in everywhere])
            inside=bridge.handle(dict(op='knowledge',query='mesh tool',project='Other',browse=True))
            self.assertEqual([r['ref'] for r in inside],['note/other'])
            listing=bridge.handle(dict(op='knowledge'))
            self.assertEqual(listing[0]['title'],'Example');self.assertTrue(listing[0]['group'])
    def test_start_project_with_helpers_folder_and_first_message(self):
        config=self.path/'sources.json';config.write_text('[]');folder=self.path/'work'/'New thing'
        with patch.object(hivedot,'CONFIG',config):
            made=bridge.handle(dict(op='start-project',name='New thing',providers=['claude'],goal='Plan the first step',folder=str(folder),kickoff=True))
            self.assertTrue(folder.is_dir());self.assertNotIn('warning',made);self.assertEqual(made['draft'],'')
            sources=json.loads(config.read_text())
            self.assertEqual([s['project'] for s in sources],['New thing','New thing']);self.assertEqual(sources[1]['folder'],str(folder.resolve()))
            body=self.fixture.db.execute('SELECT body FROM messages WHERE room=?',(made['room'],)).fetchone()[0]
            self.assertIn('Plan the first step',body);self.assertIn(str(folder),body)
            self.assertEqual(self.fixture.db.execute("SELECT count(*) FROM turns WHERE room=? AND state='queued'",(made['room'],)).fetchone()[0],1)
            held=bridge.handle(dict(op='start-project',name='Quiet start',providers=['codex'],goal='Not yet',kickoff=False))
            self.assertEqual(held['draft'],'Not yet')
            self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages WHERE room=?',(held['room'],)).fetchone()[0],0)
            with self.assertRaisesRegex(ValueError,'full path'):bridge.handle(dict(op='start-project',name='Bad',providers=['codex'],folder='relative/path'))
            with self.assertRaises(ValueError):bridge.handle(dict(op='start-project',name='Nobody'))
    def test_dismiss_expired_leaves_other_issues(self):
        self.fixture.job('expired')
        self.fixture.db.execute("INSERT INTO deliveries VALUES('wake-two','test',1,1,'Bob','b','test-route',2,'unconfirmed',1,'overdue')");self.fixture.db.commit()
        done=bridge.handle(dict(op='dismiss-expired'))
        self.assertEqual((done['dismissed'],len(done['undo'])),(1,1))
        # Taking it back puts the alert up again for review, once; nothing is sent again.
        self.assertEqual(bridge.handle(dict(op='undo',tokens=done['undo'])),dict(restored=1,late=0))
        self.assertEqual(self.fixture.db.execute("SELECT state FROM deliveries WHERE state IN ('queued','sending')").fetchall(),[])
        with self.assertRaisesRegex(ValueError,'no longer be undone'):bridge.handle(dict(op='undo',tokens=done['undo']))
        with self.assertRaisesRegex(ValueError,'Nothing to undo'):bridge.handle(dict(op='undo',tokens=[]))
        back=bridge.handle(dict(op='room',action='summary'))['rooms'][0]['issues']
        self.assertEqual(len(back),2);self.assertIn('unconfirmed',[i['state'] for i in back])
        bridge.handle(dict(op='room',action='dismiss',room='test',value=next(i['ticket'] for i in back if i['ticket']!='wake-two')))
        self.assertEqual([i['ticket'] for i in bridge.handle(dict(op='room',action='summary'))['rooms'][0]['issues']],['wake-two'])
    def test_a_long_brief_is_kept_whole_and_asked_for_by_version(self):
        body=''.join(f'Step {n}: prepare the süd bed 南.\n' for n in range(12000))
        self.assertGreater(len(body),300000)
        before=self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        saved=bridge.handle(dict(op='brief-save',room='test',title='Garden plan',body=body))
        self.assertEqual((saved['revision'],saved['characters'],'asked' in saved),(1,len(body),False))
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0],before)       # saving wakes nobody
        self.assertEqual(bridge.handle(dict(op='brief-save',room='test',title='Garden plan',body=body))['revision'],1)   # a repeated save is the same one
        opened=bridge.handle(dict(op='brief-open',room='test',id=saved['id']))
        self.assertEqual((opened['text'],opened['revision'],opened['title']),(body,1,'Garden plan'))
        changed=bridge.handle(dict(op='brief-save',room='test',title='Garden plan',body=body+'Done.',id=saved['id'],base_revision=1,ask=True))
        self.assertEqual(changed['revision'],2)
        asked=self.fixture.db.execute('SELECT body FROM messages WHERE id=?',(changed['asked'],)).fetchone()[0]
        self.assertIn('revision 2',asked);self.assertIn(saved['id'],asked);self.assertIn('hive_brief_read',asked);self.assertLess(len(asked),700)
        with self.assertRaisesRegex(ValueError,'read the latest revision'):bridge.handle(dict(op='brief-save',room='test',title='Garden plan',body='Other',id=saved['id'],base_revision=1))
        again=bridge.handle(dict(op='brief-ask',room='test',id=saved['id'],revision=2,title='Garden plan',characters=len(body)+5))
        self.assertEqual(again['asked'],changed['asked'])       # asking twice for the same version is one request
        self.assertEqual([(b['title'],b['revision']) for b in bridge.handle(dict(op='briefs',room='test'))],[('Garden plan',2)])
    def test_connector_line_is_for_that_chat_only(self):
        found=bridge.handle(dict(op='connectors',room='test'))
        self.assertTrue(found['available'])
        self.assertEqual([(c['chat'],c['provider']) for c in found['chats']],[('Alice','codex')])
        line=found['chats'][0]['command']
        self.assertTrue(line.startswith('codex mcp add hive-test -- '));self.assertTrue(line.endswith('mcp_server.py --profile '+str(self.fixture.path/'profile.json')))
        self.assertEqual(bridge.handle(dict(op='connectors',room='nowhere'))['chats'],[])
    def test_connecting_an_assistant_from_the_app(self):
        import os,uuid
        home=self.path/'home';tools=self.path/'bin';home.mkdir();tools.mkdir()
        # Stand-ins for the two assistants' own programs: they record a connector the way the real ones do.
        (tools/'codex').write_text("""#!/usr/bin/python3 -I
import json,os,sys
from pathlib import Path
a=sys.argv[1:];f=Path(os.environ['HOME'])/'.codex/config.toml';f.parent.mkdir(exist_ok=True)
side=f.with_suffix('.json');servers=json.loads(side.read_text()) if side.exists() else {}
if os.environ.get('REFUSE'):sys.exit('not signed in')
if a[:2]==['mcp','add']:c=a[a.index('--')+1:];servers[a[2]]=dict(command=c[0],args=c[1:])
elif a[:2]==['mcp','remove']:servers.pop(a[2])
side.write_text(json.dumps(servers))
f.write_text(''.join(f'[mcp_servers."{n}"]\\ncommand = {json.dumps(v["command"])}\\nargs = {json.dumps(v["args"])}\\n' for n,v in servers.items()))
""")
        (tools/'claude').write_text("""#!/usr/bin/python3 -I
import json,os,sys
from pathlib import Path
a=sys.argv[1:];f=Path(os.environ['HOME'])/'.claude.json';all=json.loads(f.read_text()) if f.exists() else {}
assert a[2:4]==['-s','local'],a
here=all.setdefault('projects',{}).setdefault(os.getcwd(),{}).setdefault('mcpServers',{})
if a[:2]==['mcp','add']:c=a[a.index('--')+1:];here[a[4]]=dict(type='stdio',command=c[0],args=c[1:])
elif a[:2]==['mcp','remove']:here.pop(a[4])
f.write_text(json.dumps(all))
""")
        for name in ('codex','claude'):(tools/name).chmod(0o755)
        chat=str(uuid.uuid4());folder=self.path/'work';folder.mkdir()
        self.fixture.db.execute("INSERT INTO routes VALUES(?,?,?,?)",('claude:'+chat,'claude',chat,'Bob chat'))
        self.fixture.db.execute("INSERT INTO connections VALUES('test','b',?,'profile-b.json')",('claude:'+chat,));self.fixture.db.commit()
        def chats():return {c['chat']:c for c in bridge.handle(dict(op='connectors',room='test'))['chats']}
        with patch.object(bridge,'HOME',home),patch.dict(os.environ,dict(HOME=str(home),PATH=str(tools)+':/usr/bin')):
            seen=chats()
            self.assertEqual((seen['Alice']['state'],seen['Alice']['can'],seen['Alice']['reach']),('no',True,'every Codex chat on this computer'))
            # Claude Code keeps connectors per folder, so Hive has to know the chat's folder first.
            self.assertEqual((seen['Bob chat']['can'],seen['Bob chat']['why']),(False,'Open that chat once, so Hive can see which folder it works in.'))
            with self.assertRaisesRegex(ValueError,'Open that chat once'):bridge.handle(dict(op='connect',room='test',person='b'))
            record=home/'.config/Claude/claude-code-sessions/x/y/local_1.json';record.parent.mkdir(parents=True)
            record.write_text(json.dumps(dict(sessionId='local_1',cliSessionId=chat,cwd=str(folder),title='Bob chat')))
            self.assertEqual(chats()['Bob chat']['reach'],'every Claude Code chat opened in '+str(folder))
            done=bridge.handle(dict(op='connect',room='test',person='b'))
            self.assertEqual((done['state'],done['changed'],done['assistant']),('connected',True,'Claude Code'))
            saved=json.loads((home/'.claude.json').read_text())['projects'][str(folder)]['mcpServers']['hive-test']
            self.assertEqual(saved['args'][-2:],['--profile',str(self.fixture.path/'profile-b.json')])
            # Codex: one list for all its chats.
            self.assertEqual(bridge.handle(dict(op='connect',room='test',person='a'))['state'],'connected')
            self.assertEqual(bridge.handle(dict(op='connect',room='test',person='a'))['changed'],False)
            self.assertEqual({k:v['state'] for k,v in chats().items()},{'Alice':'connected','Bob chat':'connected'})
            # A second Codex chat in the same project cannot quietly take over the first one's identity.
            other=str(uuid.uuid4())
            self.fixture.db.execute("INSERT INTO routes VALUES(?,?,?,?)",('codex:'+other,'codex',other,'Carol'))
            self.fixture.db.execute("INSERT INTO connections VALUES('test','c',?,'profile-c.json')",('codex:'+other,));self.fixture.db.commit()
            self.assertEqual(chats()['Carol']['state'],'other')
            with self.assertRaisesRegex(ValueError,'belongs to another chat'):bridge.handle(dict(op='connect',room='test',person='c'))
            with self.assertRaisesRegex(ValueError,'belongs to another chat'):bridge.handle(dict(op='disconnect',room='test',person='c'))
            # Taking it out again, and an assistant that refuses.
            self.assertEqual(bridge.handle(dict(op='disconnect',room='test',person='a'))['state'],'no')
            self.assertEqual({k:v['state'] for k,v in chats().items()},{'Alice':'no','Bob chat':'connected','Carol':'no'})
            with patch.dict(os.environ,dict(REFUSE='1')),self.assertRaisesRegex(ValueError,'did not confirm the change: not signed in'):
                bridge.handle(dict(op='connect',room='test',person='a'))
            self.assertEqual(bridge.handle(dict(op='disconnect',room='test',person='b'))['state'],'no')
            with self.assertRaisesRegex(ValueError,'not in this project'):bridge.handle(dict(op='connect',room='test',person='nobody'))
        # Without the assistant's program on this computer the button says why instead of failing later.
        with patch.object(bridge,'HOME',home),patch.dict(os.environ,dict(HOME=str(home),PATH=str(self.path/'empty'))):
            self.assertEqual(chats()['Alice']['why'],'Codex is not installed on this computer.')
    def test_activity_opens_without_a_service_manager(self):
        def absent(command,**options):
            self.assertEqual(command[0],'systemctl');raise FileNotFoundError('systemctl')
        with patch.object(bridge.subprocess,'run',absent):
            status=bridge.handle(dict(op='health'))
        self.assertEqual([(s['name'],s['state']) for s in status['services']],[(unit,'unavailable') for unit in bridge.UNITS])
    def test_activity_asks_the_service_manager_once_for_all_services(self):
        from types import SimpleNamespace
        asked=[]
        def one(command,**options):
            asked.append(command);return SimpleNamespace(stdout='active\n'+'inactive\n'*(len(bridge.UNITS)-1),returncode=3)
        with patch.object(bridge.subprocess,'run',one):
            status=bridge.handle(dict(op='health'))
        self.assertEqual(len(asked),1);self.assertEqual(asked[0][-len(bridge.UNITS):],list(bridge.UNITS))
        self.assertEqual([s['state'] for s in status['services']],['active']+['inactive']*(len(bridge.UNITS)-1))
        # An answer that does not cover every service is not matched to the wrong ones.
        with patch.object(bridge.subprocess,'run',lambda command,**options:SimpleNamespace(stdout='active\n',returncode=0)):
            self.assertEqual(bridge.active('one','two'),['unavailable','unavailable'])
    def test_a_page_of_claude_chats_reads_the_session_records_once(self):
        home=self.path/'home';records=home/'.config/Claude/claude-code-sessions/account';records.mkdir(parents=True)
        (records/'local_one.json').write_text(json.dumps(dict(sessionId='local_chat-1',cliSessionId='cli-1',cwd='/work/one')))
        (records/'local_two.json').write_text(json.dumps(dict(sessionId='local_chat-2',cwd='/work/two')))
        (records/'local_nowhere.json').write_text(json.dumps(dict(sessionId='local_chat-4')))
        (records/'local_bad.json').write_text('not json');(records/'local_list.json').write_text('[1]')
        (home/'.claude/sessions').mkdir(parents=True)
        (home/'.claude/sessions/s.json').write_text(json.dumps(dict(sessionId='cli-3',cwd='/work/three')))
        with self.fixture.db as db:
            db.executemany("INSERT INTO routes VALUES(?,'claude',?,?)",[('r1','chat-1','Cara'),('r2','cli-3','Dan'),('r3','chat-4','Eve')])
            db.executemany("INSERT INTO connections VALUES('test',?,?,?)",[('c','r1','c.json'),('d','r2','d.json'),('e','r3','e.json')])
        with patch.object(bridge,'HOME',home):
            self.assertEqual(bridge.claude_folders(),{'cli-1':'/work/one','chat-1':'/work/one','chat-2':'/work/two','cli-3':'/work/three'})
            self.assertEqual((bridge.chat_folder('claude','chat-2'),bridge.chat_folder('claude','unknown'),bridge.chat_folder('codex','chat-2')),('/work/two',None,None))
            with patch.object(bridge,'claude_folders',wraps=bridge.claude_folders) as read:
                chats={c['chat']:c['folder'] for c in bridge.handle(dict(op='connectors',room='test'))['chats']}
        self.assertEqual(read.call_count,1)
        self.assertEqual(chats,{'Alice':None,'Cara':'/work/one','Dan':'/work/three','Eve':None})
    def test_backup_status_reports_missing_folder(self):
        with patch.dict(bridge.BACKUPS,{'Chat board':(self.path/'none','board-*.db')}):
            status=bridge.handle(dict(op='health'))['backups']
        self.assertEqual((status[0]['latest'],status[0]['kept']),(None,0))

class NewInstall(unittest.TestCase):
    """Hive with its engines shipped beside it, on a computer that has never run it."""
    def ask(self,path=None,**request):
        import os,subprocess
        done=subprocess.run([sys.executable,str(self.lib/'bridge.py')],input=json.dumps(request),capture_output=True,text=True,timeout=60,
                            env=dict(PATH=path or os.environ['PATH'],HOME=str(self.home)))
        return json.loads(done.stdout)
    def only(self,*programs):
        """A search path holding nothing but stand-ins for these assistants, whatever this computer has installed."""
        folder=Path(self.tmp.name)/('bin-'+'-'.join(programs));folder.mkdir(exist_ok=True)
        for name in programs:(folder/name).write_text('#!/bin/sh\n');(folder/name).chmod(0o755)
        return str(folder)
    def test_help_and_projects_are_honest_before_anything_is_installed(self):
        nothing=self.only()
        # Asking the Guide before setup explains the one thing to do instead of failing.
        before=self.ask(path=nothing,op='guide')
        self.assertEqual([f['title'] for f in before],['Hive is not set up yet','No AI assistant is installed yet'])
        self.assertEqual(list(self.home.iterdir()),[])
        self.ask(op='setup',name='Alex')
        # A project cannot be given an assistant this computer does not have.
        refused=self.ask(path=self.only('claude'),op='start-project',name='Garden',goal='',folder='',providers=['claude','codex'],existing=[],kickoff=False)
        self.assertIn('GPT (Codex) is not installed',refused['error'])
        self.assertEqual(self.ask(op='room',action='summary')['rooms'],[])
        self.assertEqual(self.ask(path=self.only('claude'),op='start-project',name='Garden',goal='',folder='',providers=['claude'],existing=[],kickoff=False)['name'],'Garden')
        missing=self.ask(path=nothing,op='guide')[0]
        self.assertEqual((missing['title'],missing['go'],missing['label']),('No AI assistant is installed','assistants','Show how'))
        # Each assistant comes with its maker's install page and command, so the app can show how to get it.
        for a in self.ask(path=nothing,op='setup-status')['ais']:
            self.assertTrue(a['page'].startswith('https://') and a['command'],a)
        # An assistant installed in the person's own folder is found even when the search path leaves that folder out.
        own=self.home/'.local/bin';own.mkdir(parents=True);(own/'grok').write_text('#!/bin/sh\n');(own/'grok').chmod(0o755)
        self.assertEqual({a['id']:a['found'] for a in self.ask(path=nothing,op='setup-status')['ais']},dict(codex=False,claude=False,grok=True))
    def setUp(self):
        import shutil,os
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.home=root/'home';self.lib=root/'lib';self.home.mkdir();(self.lib/'runtime').mkdir(parents=True)
        source=Path(__file__).resolve().parents[1]
        for name in ('bridge.py','enrollment.py','service.py'):shutil.copy(source/name,self.lib/name)
        # The same file list the package ships: a missing module shows up here, not on someone else's computer.
        import subprocess
        subprocess.run([str(source/'bin/bundle-runtime'),str(self.lib/'runtime')],check=True,
                       env=dict(os.environ,HIVE_ROOM_SOURCE=str(bridge.ROOM),HIVE_MIND_SOURCE=str(bridge.MIND)))
    def tearDown(self):self.tmp.cleanup()
    def test_setup_then_first_project(self):
        status=self.ask(op='setup-status')
        self.assertEqual((status['ready'],status['owner']),(False,''))
        self.assertEqual(self.ask(op='context'),dict(projects={},owner=''))
        self.assertIn('owner name',self.ask(op='setup',name=' ')['error'])
        self.assertEqual(list(self.home.iterdir()),[])
        done=self.ask(op='setup',name='Alex')
        self.assertEqual((done['ready'],done['owner']),(True,'Alex'))
        # Setup never replaces what is there.
        self.assertEqual(self.ask(op='setup',name='Someone else')['owner'],'Alex')
        self.assertEqual(self.ask(op='room',action='summary')['rooms'],[])
        self.assertEqual((lambda w:(w['catalog'],w['available']))(self.ask(op='workers')),([],True))
        self.assertIn('not part of Hive',self.ask(op='worker-run',name='x',room='r',request='1').get('error',''))
        self.assertEqual(self.ask(op='knowledge',query=''),[])
        made=self.ask(path=self.only('claude')+':/usr/bin',op='start-project',name='Garden',goal='Plan it',folder=str(self.home/'Projects/garden'),providers=['claude'],existing=[],kickoff=False)
        self.assertEqual((made['name'],made.get('warning')),('Garden',None))
        self.assertEqual(self.ask(op='context'),dict(projects={made['room']:'Garden'},owner='Alex'))
        note=self.ask(op='note',room=made['room'],text='Tomatoes go in the south bed')
        self.assertTrue(self.ask(op='knowledge',query='tomato')[0]['body'].startswith('Alex:'),note)
        # Everything this person made is under their own folders, and nothing of the original PC came along.
        files=sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*') if p.is_file() and not p.name.startswith('.settings'))
        self.assertEqual([f for f in files if not f.endswith(('-wal','-shm'))],['.config/hive/sources.json','.local/state/hive/board/room.db','.local/state/hive/knowledge/hive.db'])
        self.assertNotIn(str(Path.home()),(self.home/'.config/hive/sources.json').read_text().replace(str(self.home),''))
    def test_unusable_files_are_never_taken_for_a_working_install(self):
        board=self.home/'.local/state/hive/board/room.db';index=self.home/'.local/state/hive/knowledge/hive.db'
        board.parent.mkdir(parents=True);index.parent.mkdir(parents=True)
        def state():
            status=self.ask(op='setup-status');return status['ready'],status['board'],status['knowledge'],status['owner'],bool(status['problem'])
        # Empty files, as a setup that died halfway leaves behind.
        board.touch();index.touch()
        self.assertEqual(state(),(False,'damaged','damaged','',True))
        # Not a database at all, and a database without Hive's tables.
        board.write_bytes(b'not a database, just text that is long enough to be read as a header');index.unlink()
        with closing(sqlite3.connect(index)) as db:db.execute('CREATE TABLE other(x)')
        self.assertEqual(state(),(False,'damaged','damaged','',True))
        # Setup refuses to touch them unless the person chose to set them aside; then they are kept under another name.
        self.assertIn('left it alone',self.ask(op='setup',name='Alex')['error'])
        self.assertEqual(board.read_bytes()[:14],b'not a database')
        done=self.ask(op='setup',name='Alex',recover=True)
        self.assertEqual((done['ready'],done['owner'],done['problem']),(True,'Alex',''))
        self.assertEqual(len(list(board.parent.glob('room.db.unreadable-*'))),1)
        self.assertEqual(next(board.parent.glob('room.db.unreadable-*')).read_bytes()[:14],b'not a database')
        self.assertEqual(len(list(index.parent.glob('hive.db.unreadable-*'))),1)
        # Only one of the two present: not ready, the working one is kept, the name is already known.
        index.unlink()
        self.assertEqual(state(),(False,'ok','missing','Alex',False))
        self.assertEqual((lambda s:(s['ready'],s['owner']))(self.ask(op='setup')),(True,'Alex'))
    def test_a_board_from_before_setup_existed_still_counts(self):
        import os,subprocess
        env=dict(PATH=os.environ['PATH'],HOME=str(self.home))
        board=self.home/'.local/state/hive/board';board.mkdir(parents=True)
        with closing(sqlite3.connect(board/'room.db')) as db:
            import room,groups
            db.executescript(room.SCHEMA);groups.setup(db)
        self.ask(op='setup')
        status=self.ask(op='setup-status')
        self.assertEqual((status['ready'],status['board'],status['problem']),(True,'ok',''))
        self.assertTrue(status['owner'])
    def test_a_pc_that_used_hive_before_packaging_keeps_its_data(self):
        old=self.home/'.local/state/common-room';old.mkdir(parents=True)
        with closing(sqlite3.connect(old/'room.db')) as db:
            import room,groups
            db.executescript(room.SCHEMA);groups.setup(db)
        index=self.home/'.local/state/hivedot';index.mkdir(parents=True)
        with closing(sqlite3.connect(index/'hive.db')) as db:hivedot.prepare(db)
        status=self.ask(op='setup-status')
        self.assertEqual((status['ready'],status['database']),(True,str(old/'room.db')))
        self.assertFalse((self.home/'.local/state/hive').exists())
        # The background services follow the same decision as the app, or delivery would watch an empty place.
        import os,subprocess
        env=dict(PATH=os.environ['PATH'],HOME=str(self.home))
        where=json.loads(subprocess.run([sys.executable,str(self.lib/'service.py'),'where'],env=env,capture_output=True,text=True,timeout=30).stdout)
        self.assertEqual((where['delivery']['needs'],where['delivery']['ready']),(str(old/'room.db'),True))
        self.assertEqual((where['knowledge']['needs'],where['knowledge']['ready']),(str(index/'hive.db'),True))
        delivery=subprocess.Popen([sys.executable,str(self.lib/'service.py'),'delivery'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            with self.assertRaises(subprocess.TimeoutExpired):delivery.wait(timeout=3)
        finally:
            delivery.terminate();out,err=delivery.communicate(timeout=10)
        self.assertNotIn('Traceback',err)
        refresh=subprocess.run([sys.executable,str(self.lib/'service.py'),'knowledge'],env=env,capture_output=True,text=True,timeout=30)
        self.assertEqual((refresh.returncode,refresh.stderr),(0,''))
        self.assertFalse((self.home/'.local/state/hive').exists())
    def test_services_wait_quietly_until_setup(self):
        import os,subprocess
        env=dict(PATH=os.environ['PATH'],HOME=str(self.home))
        for job in ('delivery','knowledge'):
            done=subprocess.run([sys.executable,str(self.lib/'service.py'),job],env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual((done.returncode,done.stderr),(0,''));self.assertIn('not set up',done.stdout)
        self.assertEqual(list(self.home.iterdir()),[])
        self.ask(op='setup',name='Alex')
        where=json.loads(subprocess.run([sys.executable,str(self.lib/'service.py'),'where'],env=env,capture_output=True,text=True,timeout=30).stdout)
        self.assertEqual(where['delivery']['needs'],str(self.home/'.local/state/hive/board/room.db'));self.assertTrue(where['delivery']['ready'] and where['knowledge']['ready'])
    def test_shipped_engines_run_on_their_own(self):
        import os,subprocess
        self.ask(op='setup',name='Alex')
        env=dict(PATH=os.environ['PATH'],HOME=str(self.home))
        sync=subprocess.run([sys.executable,str(self.lib/'runtime/mind/hivedot.py'),'sync'],env=env,capture_output=True,text=True,timeout=30)
        self.assertEqual((sync.returncode,sync.stderr),(0,''))
        self.assertFalse((self.home/'.local/state/hivedot').exists())
        # Message delivery starts, finds nothing to do and keeps running until stopped.
        delivery=subprocess.Popen([sys.executable,str(self.lib/'runtime/board/replies.py')],env=dict(env,COMMON_ROOM_STATE=str(self.home/'.local/state/hive/board')),
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            with self.assertRaises(subprocess.TimeoutExpired):delivery.wait(timeout=3)
        finally:
            delivery.terminate();out,err=delivery.communicate(timeout=10)
        self.assertNotIn('Traceback',err)
        self.assertEqual(self.ask(op='health')['services'][0]['name'],'hive-delivery.service')
if __name__=='__main__':unittest.main()
