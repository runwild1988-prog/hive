"""Hive on a phone: pairing, what an unpaired or foreign page may not do, and the few things a paired phone can do."""
import http.client,json,os,socket,sys,tempfile,threading,time,types,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import bridge,phone
import board_fixture

class Phone(unittest.TestCase):
    def setUp(self):
        self.fixture=board_fixture.Board();self.fixture.setUp()
        self.temp=tempfile.TemporaryDirectory()
        self.box=phone.Store(Path(self.temp.name)/'phone.json')
        self.guide=patch.object(bridge,'guide',return_value=[dict(level='problem',title='Claude is signed out on this computer',detail='1 request is waiting.',go='sign-in-claude',label='Sign in to Claude')]);self.guide.start()
        phone._needs.update(at=0,value=[])
        self.server=phone.server(self.box,host='127.0.0.1',port=0,pause=0,deadline=0.4,limit=4)
        self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.cookie=''
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.guide.stop();self.temp.cleanup();self.fixture.tearDown()
    def ask(self,path,body=None,headers=None,cookie=None):
        link=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        send={'Cookie':'hive_phone='+(self.cookie if cookie is None else cookie)}
        if body is not None:send.update({'Content-Type':'application/json','X-Hive':'1','Origin':f'http://127.0.0.1:{self.port}'})
        send.update(headers or {})
        link.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,{k:v for k,v in send.items() if v is not None})
        reply=link.getresponse();raw=reply.read();link.close()
        kind=reply.getheader('Content-Type') or ''
        return reply.status,(json.loads(raw) if kind.startswith('application/json') else raw),reply
    def carry(self,path,data,kind,name=None,cookie=None,headers=None):
        """Send bytes as the page does for a picture or a spoken note."""
        link=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        send={'Cookie':'hive_phone='+(self.cookie if cookie is None else cookie),'Content-Type':kind,'X-Hive':'1','Origin':f'http://127.0.0.1:{self.port}'}
        if name:send['X-Hive-Name']=name
        send.update(headers or {})
        link.request('POST',path,data,send)
        reply=link.getresponse();raw=reply.read();link.close()
        return reply.status,json.loads(raw)
    def paired(self,name='Test phone'):
        status,_,reply=self.ask('/api/pair',dict(code=phone.new_code(self.box),name=name))
        self.assertEqual(status,200)
        self.cookie=reply.getheader('Set-Cookie').split(';')[0].split('=',1)[1]
        return reply.getheader('Set-Cookie')

    def test_an_unpaired_phone_sees_the_page_and_nothing_else(self):
        status,page,reply=self.ask('/')
        self.assertEqual(status,200);self.assertIn(b'Pair this phone',page)
        self.assertIn("default-src 'self'",reply.getheader('Content-Security-Policy'))
        self.assertEqual(reply.getheader('X-Frame-Options'),'DENY')
        for path in ('/app.js','/app.css','/manifest.webmanifest','/icon.png'):self.assertEqual(self.ask(path)[0],200,path)
        for path in ('/api/state','/api/room?id=test','/api/file?room=test&mid=1&n=0','/api/waiting?id=0123456789abcdef'):self.assertEqual(self.ask(path)[0],401,path)
        for path in ('/api/post','/api/read','/api/retry','/api/dismiss','/api/signout','/api/unattach','/api/upload','/api/voice'):self.assertEqual(self.ask(path,dict(room='test',text='x',ticket='wake-test'))[0],401,path)
        self.assertFalse((Path(self.temp.name)/'phone-uploads').exists())            # and nothing it sent was kept
        self.assertEqual(self.ask('/phone.py')[0],404);self.assertEqual(self.ask('/../bridge.py')[0],404)
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)
    def test_pairing_needs_the_code_from_the_computer(self):
        self.assertIn('No pairing code is active',self.ask('/api/pair',dict(code='123456'))[1]['error'])
        code=phone.new_code(self.box)
        wrong='000000' if code!='000000' else '111111'
        self.assertIn('not right',self.ask('/api/pair',dict(code=wrong))[1]['error'])
        status,_,reply=self.ask('/api/pair',dict(code=code[:3]+' '+code[3:],name='  Sam\n phone  '))   # typed with a space
        self.assertEqual(status,200)
        cookie=reply.getheader('Set-Cookie')
        for part in ('HttpOnly','SameSite=Strict','Path=/','Max-Age=7776000'):self.assertIn(part,cookie)
        self.assertNotIn('Secure',cookie)                         # plain http here; see the next test
        self.cookie=cookie.split(';')[0].split('=',1)[1]
        self.assertEqual(self.ask('/api/state')[1]['phone'],'Sam phone')
        # The code worked once and is gone; the file holds no code and no key, only hashes.
        self.assertIn('No pairing code is active',self.ask('/api/pair',dict(code=code),cookie='')[1]['error'])
        kept=self.box.path.read_text()
        self.assertNotIn(code,kept);self.assertNotIn(self.cookie.split('.')[1],kept)
        self.assertEqual(self.box.path.stat().st_mode&0o777,0o600)
    def raw(self,text,wait=3):
        """Send exactly these bytes and return what comes back until the server closes the connection."""
        with socket.create_connection(('127.0.0.1',self.port),timeout=wait) as link:
            link.sendall(text.encode());got=b''
            try:
                while chunk:=link.recv(4096):got+=chunk
            except TimeoutError:return None
        return got.decode(errors='replace')
    def post(self,extra,body='{}'):
        return self.raw(f'POST /api/pair HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: http://127.0.0.1:{self.port}\r\nX-Hive: 1\r\nContent-Type: application/json\r\n{extra}\r\n{body}')
    def test_only_addresses_hive_knows_and_secure_behind_the_owners_https_address(self):
        # A name Hive was not told about is refused before anything else: page, pairing and data alike.
        other={'Host':'pc.example.ts.net:8443'}
        self.assertEqual(self.ask('/',headers=other)[0],403)
        self.assertIn('enter the address your phone uses',self.ask('/api/state',headers=other)[1]['error'])
        with self.box.change() as state:state['address']='https://pc.example.ts.net:8443'
        self.assertEqual(self.ask('/',headers=other)[0],200)
        ours=dict(other,Origin='https://pc.example.ts.net:8443')
        # The scheme counts too: the same name over plain http is another origin.
        self.assertEqual(self.ask('/api/pair',dict(code='1'),headers=dict(other,Origin='http://pc.example.ts.net:8443'))[0],403)
        self.assertEqual(self.ask('/api/pair',dict(code='1'),headers=dict(other,Origin='https://pc.example.ts.net'))[0],403)
        # An https header from anywhere proves nothing; only the owner's own https address marks the cookie Secure.
        _,_,plain=self.ask('/api/pair',dict(code=phone.new_code(self.box)),headers={'X-Forwarded-Proto':'https'})
        self.assertNotIn('Secure',plain.getheader('Set-Cookie'))
        _,_,private=self.ask('/api/pair',dict(code=phone.new_code(self.box)),headers=ours)
        self.assertIn('; Secure',private.getheader('Set-Cookie'))
        with patch.object(phone,'home_address',return_value='198.51.100.20'):
            self.assertEqual(phone.origins(dict(port=47930,listen='local',address='')),{'http://127.0.0.1:47930','http://localhost:47930'})
            self.assertIn('http://198.51.100.20:47930',phone.origins(dict(port=47930,listen='lan',address='')))
    def test_malformed_requests_are_refused_quickly(self):
        for extra in ('Content-Length: -1\r\n','Content-Length: abc\r\n','Content-Length: 2\r\nContent-Length: 2\r\n','','Transfer-Encoding: chunked\r\n','Content-Length: +2\r\n'):
            answer=self.post(extra)
            self.assertIsNotNone(answer,extra);self.assertTrue(answer.startswith('HTTP/1.0 400'),(extra,answer[:60]))
        self.assertTrue(self.post('Content-Length: 300000\r\n').startswith('HTTP/1.0 413'))
        self.assertTrue(self.post('Content-Length: 2\r\n','[]').startswith('HTTP/1.0 400'))       # not an object
        # A change without an Origin (not sent by a browser page) is refused.
        self.assertTrue(self.raw(f'POST /api/pair HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nX-Hive: 1\r\nContent-Length: 2\r\n\r\n{{}}').startswith('HTTP/1.0 403'))
    def test_a_silent_or_slow_connection_is_closed(self):
        started=time.monotonic()
        self.assertEqual(self.raw(''),'')                                # nothing sent: closed at the deadline, no answer
        self.assertLess(time.monotonic()-started,2)
        started=time.monotonic()
        self.post('Content-Length: 50\r\n','{"code":')                    # promises more than it sends
        self.assertLess(time.monotonic()-started,2)
        self.assertEqual(self.ask('/')[0],200)                            # and the server is still there
    def test_connections_are_bounded(self):
        idle=[socket.create_connection(('127.0.0.1',self.port),timeout=3) for _ in range(4)]   # the limit in this test
        try:
            time.sleep(0.1)
            self.assertTrue(self.raw('GET / HTTP/1.1\r\nHost: x\r\n\r\n').startswith('HTTP/1.1 503'))
        finally:
            for link in idle:link.close()
        time.sleep(0.6)                                                   # the idle ones have reached their deadline
        self.assertEqual(self.ask('/')[0],200)
    def test_pairing_attempts_are_spaced_without_queueing(self):
        self.server.pause=30;self.server.paired=-30
        code=phone.new_code(self.box)
        wrong='000000' if code!='000000' else '111111'
        self.assertIn('not right',self.ask('/api/pair',dict(code=wrong))[1]['error'])
        started=time.monotonic()
        status,answer,_=self.ask('/api/pair',dict(code=code))
        self.assertEqual((status,answer['error']),(429,'Wait a moment, then try the code again.'))
        self.assertLess(time.monotonic()-started,1)                       # told at once, not held
        self.assertEqual(self.box.read()['pairing']['tries'],1)           # and it did not count as a guess
    def test_guessing_a_code_ends_after_five_tries_and_ten_minutes(self):
        code=phone.new_code(self.box)
        wrong='000000' if code!='000000' else '111111'
        for _ in range(4):self.assertIn('not right',self.ask('/api/pair',dict(code=wrong))[1]['error'])
        self.assertIn('Too many wrong codes',self.ask('/api/pair',dict(code=wrong))[1]['error'])
        self.assertIn('No pairing code is active',self.ask('/api/pair',dict(code=code))[1]['error'])   # even the right one, now
        late=phone.new_code(self.box,now=time.time()-phone.CODE_SECONDS-1)
        self.assertIn('No pairing code is active',self.ask('/api/pair',dict(code=late))[1]['error'])
        self.assertEqual(self.box.read()['devices'],[])
    def test_another_sites_page_cannot_act_for_a_paired_phone(self):
        self.paired()
        self.assertEqual(self.ask('/api/post',dict(room='test',text='hello'),headers={'X-Hive':None})[0],403)          # a plain form
        self.assertEqual(self.ask('/api/post',dict(room='test',text='hello'),headers={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.ask('/api/pair',dict(code='123456'),headers={'Origin':'https://evil.example'},cookie='')[0],403)
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)
    def test_a_paired_phone_reads_and_writes_as_the_owner(self):
        self.paired()
        self.fixture.job('unconfirmed')                                # message 1, whose wake to Alice was not confirmed
        state=self.ask('/api/state')[1]
        self.assertEqual(state['owner'],'Owner')
        self.assertEqual(state['needs'],[dict(level='problem',title='Claude is signed out on this computer',detail='1 request is waiting.',desk=True)])
        project=state['rooms'][0]
        self.assertEqual((project['id'],project['name'],project['status']),('test','Test','1 request to review'))
        self.assertEqual(project['issues'][0]['ticket'],'wake-test')
        # Sending: one message from the owner; the same request sent twice (a retry after a lost answer) is still one.
        for _ in range(2):status,sent,_=self.ask('/api/post',dict(room='test',text='  From the phone  ',request='phone-one'))
        self.assertEqual(status,200)
        rows=self.fixture.db.execute("SELECT sender,body FROM messages WHERE request='phone-one'").fetchall()
        self.assertEqual([tuple(r) for r in rows],[('owner','From the phone')])
        self.assertIn('Write a message first',self.ask('/api/post',dict(room='test',text='   '))[1]['error'])
        listed=self.ask('/api/room?id=test')[1]['messages']
        self.assertEqual([m['body'] for m in listed],['task 1','From the phone'])    # oldest first, as a chat reads
        self.assertEqual(listed[0]['kind'],'message')
        # Review from the phone: dismiss takes it off the list.
        self.assertEqual(self.ask('/api/dismiss',dict(room='test',ticket='wake-test'))[0],200)
        self.assertEqual(self.fixture.db.execute("SELECT state FROM deliveries WHERE ticket='wake-test'").fetchone()[0],'dismissed')
        self.assertEqual(self.ask('/api/state')[1]['rooms'][0]['issues'],[])
        self.assertEqual(self.ask('/api/room?id=nowhere')[0],400)
    def test_looking_again_at_nothing_new_sends_almost_nothing(self):
        self.paired();self.fixture.message(1)
        for path in ('/api/room?id=test','/api/state'):
            with self.subTest(path=path):
                join='&' if '?' in path else '?'
                status,first,reply=self.ask(path)
                mark=reply.getheader('X-Hive-Mark')
                self.assertEqual(status,200);self.assertRegex(mark,'^[0-9a-f]{16}$')
                whole=int(reply.getheader('Content-Length'))
                status,again,reply=self.ask(path+join+'have='+mark)
                self.assertEqual((status,again),(200,dict(same=True)))
                self.assertLess(int(reply.getheader('Content-Length')),whole//4)
                self.assertIsNone(reply.getheader('X-Hive-Mark'))
                # A wrong, empty or older mark gets the whole answer, as does a look without one.
                for other in ('0'*16,'',mark[:-1],'x'):
                    status,full,reply=self.ask(path+join+'have='+other)
                    self.assertEqual((full,reply.getheader('X-Hive-Mark')),(first,mark),other)
        # Something new: the same mark now gets the new answer and a new mark.
        mark=self.ask('/api/room?id=test')[2].getheader('X-Hive-Mark')
        self.ask('/api/post',dict(room='test',text='News',request='phone-news'))
        status,changed,reply=self.ask('/api/room?id=test&have='+mark)
        self.assertEqual([m['body'] for m in changed['messages']],['task 1','News'])
        self.assertNotEqual(reply.getheader('X-Hive-Mark'),mark)
        # The mark is no way in: an unpaired phone is still refused.
        self.assertEqual(self.ask('/api/room?id=test&have='+mark,cookie='')[0],401)
    def test_a_file_in_the_chat_can_be_opened_and_nothing_else(self):
        self.paired()
        shared=self.fixture.path/'plan.txt';shared.write_text('Shared plan')
        bridge.handle(dict(op='room',action='post',room='test',value='See file',attach=[str(shared)],request='file-one'))
        message=self.ask('/api/room?id=test')[1]['messages'][-1]
        self.assertEqual(message['files'],[dict(n=0,name='plan.txt',size=11,image=False)])    # no path leaves the computer
        status,raw,reply=self.ask(f"/api/file?room=test&mid={message['id']}&n=0")
        self.assertEqual((status,raw),(200,b'Shared plan'))
        self.assertTrue(reply.getheader('Content-Disposition').startswith('attachment; filename="plan.txt"'))
        for n in ('1','-1'):self.assertEqual(self.ask(f"/api/file?room=test&mid={message['id']}&n={n}")[0],400)
        self.assertEqual(self.ask('/api/file?room=test&mid=999&n=0')[0],400)
    PNG=b'\x89PNG\r\n\x1a\n'+b'picture bytes'*40
    def test_a_picture_is_uploaded_then_sent_with_the_message(self):
        self.paired('One');first=self.cookie
        waiting=Path(self.temp.name)/'phone-uploads'
        # What the phone calls it supplies only the readable part of the name; what it is, the bytes decide.
        status,kept=self.carry('/api/upload',self.PNG,'image/jpeg',name='..%2F..%2Fholiday%20snap.sh')
        self.assertEqual((status,kept['name'],kept['size']),(200,'holiday snap.png',len(self.PNG)))
        self.assertRegex(kept['id'],'^[0-9a-f]{16}$')
        folder=waiting/first.split('.')[0]/kept['id']
        self.assertEqual([f.name for f in folder.iterdir()],['holiday snap.png'])
        self.assertEqual(folder.stat().st_mode&0o777,0o700)
        status,raw,reply=self.ask('/api/waiting?id='+kept['id'])
        self.assertEqual((status,raw,reply.getheader('Content-Type')),(200,self.PNG,'image/png'))
        # Not a picture: refused and not kept. Too large: refused by its stated size.
        status,answer=self.carry('/api/upload',b'#!/bin/sh\nrm -rf /\n','image/png',name='x.png')
        self.assertEqual(status,400);self.assertIn('Only pictures',answer['error'])
        with patch.object(phone,'PICTURE_BYTES',100):self.assertEqual(self.carry('/api/upload',self.PNG,'image/png')[0],413)
        self.assertEqual(len(list(folder.parent.iterdir())),1)
        # Another paired phone cannot see or send it; nor can a made-up name reach any other file.
        self.paired('Two')
        self.assertEqual(self.ask('/api/waiting?id='+kept['id'])[0],400)
        self.assertIn('no longer waiting',self.ask('/api/post',dict(room='test',text='mine now',files=[kept['id']]))[1]['error'])
        for name in ('../'+first.split('.')[0],'..','','0'*15,'G'*16):self.assertEqual(self.ask('/api/post',dict(room='test',text='x',files=[name]))[0],400,name)
        self.assertEqual(self.ask('/api/post',dict(room='test',text='x',files=['0'*16]*9))[0],400)
        self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)
        # Its own phone sends it, with or without words; sending again after a lost answer is still one message.
        self.cookie=first
        for _ in range(2):status,sent,_=self.ask('/api/post',dict(room='test',text='',request='phone-pic',files=[kept['id']]))
        self.assertEqual(status,200)
        self.assertEqual(self.fixture.db.execute("SELECT count(*) FROM messages WHERE request='phone-pic'").fetchone()[0],1)
        message=self.ask('/api/room?id=test')[1]['messages'][-1]
        self.assertEqual(message['files'],[dict(n=0,name='holiday snap.png',size=len(self.PNG),image=True)])
        status,raw,reply=self.ask(f"/api/file?room=test&mid={message['id']}&n=0")
        self.assertEqual((status,raw,reply.getheader('Content-Type')),(200,self.PNG,'image/png'))
        # The waiting copy goes ten minutes after it was sent; one never sent, after a day; one removed, at once.
        phone.tidy(folder.parent,now=time.time()+phone.KEEP_SENT-5);self.assertTrue(folder.exists())
        phone.tidy(folder.parent,now=time.time()+phone.KEEP_SENT+5);self.assertFalse(folder.exists())
        other=self.carry('/api/upload',self.PNG,'image/png')[1]['id']
        phone.tidy(folder.parent,now=time.time()+3600);self.assertTrue((folder.parent/other).exists())
        phone.tidy(folder.parent,now=time.time()+phone.KEEP_UNSENT+5);self.assertFalse((folder.parent/other).exists())
        third=self.carry('/api/upload',b'\xff\xd8\xff\xe0'+b'j'*50,'image/heic',name='IMG_0042.HEIC')[1]
        self.assertEqual(third['name'],'IMG_0042.jpg')
        self.assertEqual(self.ask('/api/unattach',dict(id=third['id']))[1],dict(removed=True))
        self.assertEqual(self.ask('/api/unattach',dict(id=third['id']))[0],200)       # already gone is fine
        self.assertEqual(list(folder.parent.iterdir()),[])
        # No more than a set number wait at once, and a phone that is signed out takes its waiting pictures with it.
        with patch.object(phone,'WAITING',1):
            self.assertEqual(self.carry('/api/upload',self.PNG,'image/png')[0],200)
            self.assertIn('Too many pictures',self.carry('/api/upload',self.PNG,'image/png')[1]['error'])
        self.assertEqual(self.ask('/api/signout',{})[0],200)
        self.assertFalse(folder.parent.exists())
    def test_a_spoken_note_becomes_text_for_a_paired_phone_only(self):
        heard=[]
        def transcribe(device,audio,mime):
            heard.append((device,audio,mime))
            if audio==b'silence':raise ValueError('No speech detected. Try speaking closer to the phone.')
            return 'Buy more jars'
        helper=types.ModuleType('phone_voice');helper.transcribe=transcribe
        with patch.dict(sys.modules,{'phone_voice':helper}),patch.object(phone,'voice_ready',return_value=True):
            # Not paired, another site, or a plain form: refused before the recording is read or heard.
            self.assertEqual(self.carry('/api/voice',b'speech','audio/mp4',cookie='')[0],401)
            self.paired()
            self.assertEqual(self.carry('/api/voice',b'speech','audio/mp4',headers={'Origin':'https://evil.example'})[0],403)
            self.assertEqual(self.carry('/api/voice',b'speech','audio/mp4',headers={'X-Hive':'0'})[0],403)
            self.assertEqual(heard,[])
            self.assertTrue(self.ask('/api/state')[1]['voice'])
            status,answer=self.carry('/api/voice',b'speech','audio/webm;codecs=opus')
            self.assertEqual((status,answer),(200,dict(text='Buy more jars')))
            self.assertEqual(heard,[(self.cookie.split('.')[0],b'speech','audio/webm;codecs=opus')])
            status,answer=self.carry('/api/voice',b'silence','audio/mp4')
            self.assertEqual((status,answer['error']),(400,'No speech detected. Try speaking closer to the phone.'))
            with patch.object(phone,'VOICE_BYTES',3):self.assertEqual(self.carry('/api/voice',b'speech','audio/mp4')[0],413)
            self.assertEqual(self.fixture.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)      # speaking sends nothing
        with patch.object(phone,'voice_ready',return_value=False):
            self.assertFalse(self.ask('/api/state')[1]['voice'])
            status,answer=self.carry('/api/voice',b'speech','audio/mp4')
            self.assertEqual(status,501);self.assertIn('keyboard',answer['error'])
    def test_signing_out_and_old_keys(self):
        self.paired('One');first=self.cookie
        self.paired('Two')
        self.assertEqual(self.ask('/api/signout',{})[0],200)
        self.assertEqual(self.ask('/api/state')[0],401)                 # this phone is out,
        self.assertEqual(self.ask('/api/state',cookie=first)[0],200)    # the other is not
        self.assertEqual(self.ask('/api/state',cookie=first.split('.')[0]+'.wrong')[0],401)
        with self.box.change() as state:state['devices'][0]['seen']=time.time()-(phone.KEY_DAYS+1)*86400
        self.assertEqual(self.ask('/api/state',cookie=first)[0],401)    # unused for three months
        self.assertEqual(phone.forget(self.box),1);self.assertEqual(self.box.read()['devices'],[])
    def test_the_desktop_side(self):
        answers={'is-active':SimpleNamespace(stdout='active\n',stderr='',returncode=0)}
        ran=[]
        def service(*words,timeout=20):
            ran.append(words);return answers.get(words[0],SimpleNamespace(stdout='',stderr='',returncode=0))
        with patch.object(phone,'store',return_value=self.box),patch.object(phone,'service',side_effect=service),patch.object(phone,'home_address',return_value='198.51.100.20'),patch.object(phone,'picture',return_value='data:image/png;base64,AA'):
            self.assertEqual(bridge.handle(dict(op='phone',action='status'))['link'],'')      # this computer only: no address to offer
            with self.assertRaisesRegex(ValueError,'http'):bridge.handle(dict(op='phone',action='configure',listen='lan',address='my-pc'))
            with self.assertRaisesRegex(ValueError,'Choose where'):bridge.handle(dict(op='phone',action='configure',listen='everywhere'))
            home=bridge.handle(dict(op='phone',action='configure',listen='lan',address=''))
            self.assertEqual(home['link'],'http://198.51.100.20:47930');self.assertIn(('try-restart',phone.UNIT),ran)
            named=bridge.handle(dict(op='phone',action='configure',listen='lan',address='https://pc.example.ts.net:8443/'))
            self.assertEqual(named['link'],'https://pc.example.ts.net:8443')
            started=bridge.handle(dict(op='phone',action='pair'))
            self.assertRegex(started['code'],r'^\d{6}$');self.assertEqual((started['minutes'],started['qr'][:14]),(10,'data:image/png'))
            phone.pair(self.box,started['code'],'Kitchen tablet')
            devices=bridge.handle(dict(op='phone',action='status'))['devices']
            self.assertEqual([d['name'] for d in devices],['Kitchen tablet']);self.assertNotIn('hash',devices[0])
            self.assertEqual(bridge.handle(dict(op='phone',action='remove',device=devices[0]['id']))['devices'],[])
            answers['is-active']=SimpleNamespace(stdout='inactive\n',stderr='',returncode=3)
            with self.assertRaisesRegex(ValueError,'Turn phone access on first'):bridge.handle(dict(op='phone',action='pair'))
            answers['enable']=SimpleNamespace(stdout='',stderr='Failed to enable unit: Unit hive-phone.service does not exist\n',returncode=1)
            with self.assertRaisesRegex(ValueError,'could not be started.*does not exist'):bridge.handle(dict(op='phone',action='enable'))

if __name__=='__main__':unittest.main()
