import json,os,sqlite3,subprocess,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import bridge,hivedot
import board_fixture

class Connector(unittest.TestCase):
    """An assistant talking to Hive through the MCP server, as one chat in one temporary group."""
    def setUp(self):
        self.fixture=board_fixture.Board();self.fixture.setUp()
        self.fixture.job(state='waiting',started=0)      # Alice has been woken for message 1
        self.mind=tempfile.TemporaryDirectory();mind=Path(self.mind.name)
        with closing(sqlite3.connect(mind/'hive.db')) as db,db:
            hivedot.prepare(db)
            import wake_brief;db.executescript(wake_brief.SCHEMA)
            hivedot.save(db,'Test','Installed software','Package · blender','1','3D creation suite')
        (mind/'sources.json').write_text(json.dumps([dict(name='Test board',project='Test',database=str(self.fixture.path/'room.db'),room='test',wake_briefs=True,brief_items=3)]))
        env=dict(os.environ,COMMON_ROOM_STATE=str(self.fixture.path),HIVE_ROOM_SOURCE=str(bridge.ROOM),HIVEDOT_STATE=str(mind),HIVEDOT_CONFIG=str(mind/'sources.json'))
        self.server=subprocess.Popen([sys.executable,str(ROOT/'mcp_server.py'),'--profile',str(self.fixture.path/'profile.json')],
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
        self.n=0
    def tearDown(self):
        self.server.stdin.close();self.server.wait(timeout=10);self.server.stdout.close();self.server.stderr.close()
        self.mind.cleanup();self.fixture.tearDown()
    def send(self,method,params=None,notify=False):
        message=dict(jsonrpc='2.0',method=method)
        if params is not None:message['params']=params
        if not notify:self.n+=1;message['id']=self.n
        self.server.stdin.write(json.dumps(message)+'\n');self.server.stdin.flush()
        if notify:return None
        reply=json.loads(self.server.stdout.readline())
        self.assertEqual((reply['jsonrpc'],reply['id']),('2.0',self.n))
        return reply
    def use(self,name,**arguments):
        result=self.send('tools/call',dict(name=name,arguments=arguments))['result']
        text=result['content'][0]['text']
        return result['isError'],(text if result['isError'] or name=='hive_rules' else json.loads(text))
    def test_an_assistant_can_do_a_whole_request(self):
        hello=self.send('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1')))['result']
        self.assertEqual(hello['protocolVersion'],'2025-06-18')
        self.assertEqual(hello['capabilities'],dict(tools={}))
        # The rules arrive with the connection: nobody has to explain how the group works.
        self.assertIn('claim',hello['instructions'].lower());self.assertIn('once',hello['instructions'].lower())
        self.send('notifications/initialized',notify=True)
        self.assertEqual(self.send('ping')['result'],{})
        tools=self.send('tools/list')['result']['tools']
        self.assertEqual(len({t['name'] for t in tools}),len(tools))
        for t in tools:
            self.assertTrue(t['name'].startswith('hive_') and t['description'] and t['inputSchema']['type']=='object',t)
            self.assertNotIn('profile',t['inputSchema']['properties']);self.assertNotIn('sender',t['inputSchema']['properties'])
        self.assertEqual(self.use('hive_rules')[1],hello['instructions'])
        # Woken for a request: read it, take the task, answer once.
        failed,delivery=self.use('hive_delivery',ticket='wake-test')
        self.assertFalse(failed);self.assertEqual(delivery[0]['body'],'task 1')
        self.assertEqual(self.use('hive_reply_status',ticket='wake-test')[1]['replied'],False)
        claim=self.use('hive_claim',title='Do task 1')[1]['id']
        self.assertEqual([c['title'] for c in self.use('hive_team')[1]['claims']],['Do task 1'])
        self.assertFalse(self.use('hive_renew',claim_id=claim)[0])
        self.assertFalse(self.use('hive_post',text='Halfway there')[0])
        self.assertFalse(self.use('hive_finish',claim_id=claim)[0])
        reply=self.use('hive_reply',ticket='wake-test',text='Done: task 1, checked by hand.')[1]
        self.assertEqual(self.use('hive_reply_status',ticket='wake-test')[1],dict(replied=True,message_id=reply['id'],state='replied'))
        self.assertEqual(self.use('hive_ack',ids=[1])[1],dict(ok=True))
        self.assertEqual(self.use('hive_inbox')[1],[])
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            # Everything was written as Alice, the chat this connection belongs to.
            self.assertEqual({r[0] for r in db.execute("SELECT sender FROM messages WHERE id>1")},{'a'})
            self.assertEqual(db.execute("SELECT body FROM messages WHERE request='wake-test'").fetchone()[0],'Done: task 1, checked by hand.')
            # A progress note wakes nobody.
            self.assertEqual(db.execute("SELECT count(*) FROM deliveries WHERE ticket!='wake-test' AND ticket NOT LIKE 'read-%'").fetchone()[0],0)
        # Shared knowledge: look before building, save what is worth keeping.
        self.assertIn('blender',json.dumps(self.use('hive_find_software',query='blender')[1]))
        self.assertTrue(self.use('hive_save_note',text='Task 1 needs the south bed',evidence='Test #1')[1]['ref'].startswith('note/'))
    def test_long_briefs_and_project_knowledge(self):
        self.send('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1')))
        # Far longer than a message or a command line can carry, with characters that take more than one byte.
        body=''.join(f'Section {n}: wire the süd bed — 南 — step {n}.\n' for n in range(9000))
        self.assertGreater(len(body),300000)
        saved=self.use('hive_brief_save',title='Garden plan',body=body)[1]
        self.assertEqual(saved['revision'],1)
        # The same save sent again is the same revision, not a second one.
        self.assertEqual(self.use('hive_brief_save',title='Garden plan',body=body)[1],saved)
        self.assertEqual([(b['id'],b['title'],b['revision'],b['characters']) for b in self.use('hive_brief_list')[1]],[(saved['id'],'Garden plan',1,len(body))])
        read,offset,parts='',0,0
        while offset is not None:
            part=self.use('hive_brief_read',id=saved['id'],revision=1,offset=offset)[1]
            self.assertLessEqual(len(part['text']),20000)
            read+=part['text'];offset=part['next_offset'];parts+=1
        self.assertEqual(read,body);self.assertGreater(parts,10)
        # A change names the revision it was made from; a stale one is refused instead of overwriting.
        second=self.use('hive_brief_save',title='Garden plan',body=body+'One more thing.',id=saved['id'],base_revision=1)[1]
        self.assertEqual(second['revision'],2)
        failed,why=self.use('hive_brief_save',title='Garden plan',body='Replaces everything',id=saved['id'],base_revision=1)
        self.assertTrue(failed);self.assertIn('read the latest revision',why)
        self.assertEqual(self.use('hive_brief_read',id=saved['id'],revision=1)[1]['characters'],len(body))
        self.assertTrue(self.use('hive_brief_read',id='nope')[0])
        # Saving a brief wakes nobody and posts nothing.
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE id>1").fetchone()[0],0)
        # The project's own knowledge can be searched.
        self.use('hive_save_note',text='Tomatoes go in the south bed',evidence='Test #1')
        found=self.use('hive_search_knowledge',query='where do tomatoes go')[1]['results']
        self.assertTrue(found and '[Tomatoes]' in found[0]['excerpt'],found)
        self.assertEqual(self.use('hive_search_knowledge',query='zebra')[1]['results'],[])
    def test_attachments_are_copied_and_returned_with_replies(self):
        doc=self.fixture.path/'plan.txt';doc.write_text('Shared plan')
        video=self.fixture.path/'clip.mp4';video.write_bytes(b'\x00binary-video-fixture')
        failed,reply=self.use('hive_reply',ticket='wake-test',text='Files ready',attachments=[str(doc),str(video)])
        self.assertFalse(failed,reply)
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            files=db.execute('SELECT path,name FROM attachments WHERE mid=? ORDER BY slot',(reply['id'],)).fetchall()
        self.assertEqual([x[1] for x in files],['plan.txt','clip.mp4'])
        self.assertEqual(Path(files[0][0]).read_text(),'Shared plan')
        self.assertEqual(Path(files[1][0]).read_bytes(),video.read_bytes())
        self.assertNotEqual(files[0][0],str(doc))
        # A different authenticated recipient gets the attachment paths in its inbox.
        import mcp_server
        profile=self.fixture.path/'bob.json'
        profile.write_text(json.dumps(dict(room='test',person='b',token='bob')))
        from unittest.mock import patch
        with patch.dict(os.environ,COMMON_ROOM_STATE=str(self.fixture.path)):
            inbox=mcp_server.Hive(profile).call('hive_inbox',{})
        received=next(m for m in inbox if m['id']==reply['id'])
        self.assertEqual([Path(a['path']).read_bytes() for a in received['attachments']],[doc.read_bytes(),video.read_bytes()])
        self.assertFalse(self.use('hive_post',text='Progress document',attachments=[str(doc)])[0])
        for bad in ('not-an-array', ['relative.txt'], [str(doc)]*9, [str(self.fixture.path/'missing.pdf')]):
            failed,why=self.use('hive_post',text='Invalid',attachments=bad)
            self.assertTrue(failed,why)

    def test_text_that_starts_with_a_dash_is_text(self):
        # A list written without spaces, or a one-word answer, once reached the board as an unknown option.
        for words in ('-done','-one\n-two','--force was the cause','-v'):
            failed,posted=self.use('hive_post',text=words)
            self.assertFalse(failed,posted)
        reply=self.use('hive_reply',ticket='wake-test',text='-fixed')
        self.assertFalse(reply[0],reply[1])
        self.assertFalse(self.use('hive_claim',title='-odd task name')[0])
        self.assertTrue(self.use('hive_save_note',text='-a note that starts with a dash',evidence='-and so does this')[1]['ref'].startswith('note/'))
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            bodies=[r[0] for r in db.execute("SELECT body FROM messages WHERE id>1 ORDER BY id")]
        self.assertEqual(bodies,['-done','-one\n-two','--force was the cause','-v','-fixed','Claimed: -odd task name'])
    def test_one_answer_can_name_the_other_requests_it_answers(self):
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db,db:
            db.execute("INSERT INTO messages VALUES('test',2,'owner',NULL,'task 2','2026-11-01T00:00:01Z','2')")
            db.execute("INSERT INTO deliveries VALUES('wake-second','test',2,2,'Alice','a','test-route',1,'waiting',0,'')")
            db.execute("INSERT INTO deliveries VALUES('wake-bobs','test',2,2,'Bob','b','test-route',2,'waiting',0,'')")
        self.assertIn('covers',next(t for t in self.send('tools/list')['result']['tools'] if t['name']=='hive_reply')['inputSchema']['properties'])
        self.assertEqual(self.use('hive_delivery',ticket='wake-second')[1][-1]['your_open_requests'],[dict(ticket='wake-test',message=1)])
        # Someone else's request, or something that is not a request ID, is refused and nothing is posted.
        for bad in (['wake-bobs'],['wake-test,wake-bobs'],['read-x'],'wake-test',['wake-test']*11):
            failed,why=self.use('hive_reply',ticket='wake-second',text='Both done',covers=bad)
            self.assertTrue(failed,why)
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE id>2").fetchone()[0],0)
        reply=self.use('hive_reply',ticket='wake-second',text='Both done',covers=['wake-test'])[1]
        self.assertEqual(self.use('hive_reply_status',ticket='wake-test')[1],dict(replied=False,message_id=None,state='replied',covered_by=reply['id']))
        with closing(sqlite3.connect(self.fixture.path/'room.db')) as db:
            self.assertEqual(db.execute("SELECT state FROM deliveries WHERE ticket='wake-bobs'").fetchone()[0],'waiting')
    def test_malformed_calls_do_not_stop_the_connection(self):
        self.assertEqual(self.send('tools/call',['hive_inbox'])['error']['code'],-32602)
        self.assertEqual(self.send('tools/call',dict(name='hive_inbox',arguments=['x']))['error']['code'],-32602)
        self.assertEqual(self.send('initialize','2025-06-18')['error']['code'],-32602)
        self.assertEqual(self.send('ping')['result'],{})
        self.assertEqual(self.use('hive_inbox')[1][0]['id'],1)

    def test_mistakes_come_back_as_readable_answers(self):
        self.send('initialize',dict(protocolVersion='1999-01-01',capabilities={},clientInfo=dict(name='test',version='1')))
        failed,why=self.use('hive_delivery',ticket='wake-someone-elses')
        self.assertTrue(failed);self.assertIn('Unknown delivery',why)
        self.assertEqual(self.send('tools/call',dict(name='hive_reply',arguments=dict(ticket='wake-test')))['error']['code'],-32602)
        self.assertEqual(self.send('tools/call',dict(name='shell',arguments={}))['error']['code'],-32602)
        self.assertEqual(self.send('resources/list')['error']['code'],-32601)
        self.server.stdin.write('not json\n');self.server.stdin.flush()
        self.assertEqual(json.loads(self.server.stdout.readline())['error']['code'],-32700)
        # An unknown protocol version gets the newest one this server speaks.
        self.assertEqual(self.send('initialize',dict(protocolVersion='1999-01-01'))['result']['protocolVersion'],'2025-11-25')
if __name__=='__main__':unittest.main()
