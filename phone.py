#!/usr/bin/env python3
"""Hive on a phone: a small web page served from this computer.

The phone is a remote control. Chats, the board and the assistants stay on the computer; the page reads and writes
them through the same requests the desktop window makes (bridge.py). Nothing is stored on the phone but a sign-in
cookie and unsent drafts.

A phone must be paired once: the desktop app shows a six-digit code, valid for ten minutes and five tries. The phone
then holds a random key in a cookie; this computer keeps only its hash. Phone access is off until its owner turns it on.

    phone.py serve        run the server (the hive-phone user service does this)
"""
import fcntl, hashlib, hmac, json, mimetypes, os, secrets, shutil, socket, subprocess, sys, threading, time, uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

HERE=Path(__file__).resolve().parent
PORT=47930
UNIT='hive-phone.service'
CODE_SECONDS=600        # a pairing code is good for ten minutes
CODE_TRIES=5            # and five attempts
KEY_DAYS=90             # a paired phone stays signed in this long after it was last used
PICTURE_BYTES=20*1024*1024      # one picture sent from the phone
VOICE_BYTES=8*1024*1024         # one spoken note
WAITING=16              # pictures one phone may have waiting to be sent, over all its drafts
KEEP_UNSENT=86400       # a picture never sent is forgotten after a day,
KEEP_SENT=600           # one that was sent, ten minutes later (so sending again after a lost answer still works)
PICTURES=((b'\xff\xd8\xff','.jpg','image/jpeg'),(b'\x89PNG\r\n\x1a\n','.png','image/png'),(b'GIF87a','.gif','image/gif'),(b'GIF89a','.gif','image/gif'))
BAD='Hive did not understand that request.'
WORKING=('waiting','queued','sending')
HELD='Claude is signed out'

def digest(text):return hashlib.sha256(text.encode()).hexdigest()

class Store:
    """The few facts phone access keeps, in one private file. Every change is made under a lock and written whole."""
    def __init__(self,path):self.path=Path(path)
    def read(self):
        try:state=json.loads(self.path.read_text())
        except (OSError,ValueError):state={}
        return dict(dict(port=PORT,listen='local',address='',devices=[],pairing=None),**(state if isinstance(state,dict) else {}))
    @contextmanager
    def change(self):
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with open(self.path.with_suffix('.lock'),'w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            state=self.read()
            try:yield state
            finally:        # also when the change ends in a refusal: a wrong code must still count
                fresh=self.path.with_suffix('.new')
                fresh.touch(mode=0o600);fresh.write_text(json.dumps(state,indent=1))
                os.replace(fresh,self.path)

def store():
    import bridge
    return Store(bridge.STATE_HOME/'phone.json')

def new_code(store,now=None):
    """A fresh pairing code. It replaces any earlier one; only its hash is kept."""
    code=f'{secrets.randbelow(10**6):06d}'
    with store.change() as state:
        state['pairing']=dict(hash=digest(code),expires=(now or time.time())+CODE_SECONDS,tries=0)
    return code

def pair(store,code,name,now=None):
    """Exchange the code shown on the computer for this phone's own key. Returns the cookie value."""
    now=now or time.time()
    with store.change() as state:
        pairing=state.get('pairing')
        if not pairing or pairing['expires']<now:
            state['pairing']=None
            raise ValueError('No pairing code is active. On the computer, open Hive, choose App settings, Phone, then Pair a phone.')
        if not hmac.compare_digest(pairing['hash'],digest(''.join(c for c in str(code) if c.isdigit()))):
            pairing['tries']+=1
            if pairing['tries']>=CODE_TRIES:
                state['pairing']=None
                raise ValueError('Too many wrong codes. Ask for a new code on the computer.')
            raise ValueError('That code is not right. Check it on the computer and try again.')
        key=secrets.token_urlsafe(32);device=secrets.token_hex(4)
        name=' '.join(str(name or '').split())[:40] or 'Phone'
        state['devices'].append(dict(id=device,name=name,hash=digest(key),created=now,seen=now))
        state['pairing']=None
    return device+'.'+key

def known(store,value,now=None):
    """The paired phone this cookie belongs to, or None."""
    now=now or time.time()
    device,_,key=str(value or '').partition('.')
    found=next((d for d in store.read()['devices'] if d['id']==device),None)
    if not found or not key or not hmac.compare_digest(found['hash'],digest(key)):return None
    if now-found['seen']>KEY_DAYS*86400:return None
    if now-found['seen']>300:           # note use now and then, not on every request
        with store.change() as state:
            for d in state['devices']:
                if d['id']==device:d['seen']=now
    return found

def forget(store,device=None):
    """Sign one phone out, or all of them. Pictures it had waiting go with it."""
    with store.change() as state:
        gone=[d['id'] for d in state['devices'] if not (device and d['id']!=device)]
        state['devices']=[d for d in state['devices'] if d['id'] not in gone]
    for one in gone:shutil.rmtree(waiting(store,one),ignore_errors=True)
    return len(gone)

# ── Pictures a phone attaches ─────────────────────────────────────────────────────────────────────────────────────
# A picture is uploaded when it is chosen or pasted, and waits in a private folder of its phone until the message it
# belongs to is sent. The board then keeps its own copy, as for a file attached on the computer.
def waiting(store,device):return store.path.parent/'phone-uploads'/device

def picture_kind(start):
    """What the first bytes say this is: (ending, type) for a picture the chat can show, else None."""
    for mark,ending,kind in PICTURES:
        if start.startswith(mark):return ending,kind
    if start[:4]==b'RIFF' and start[8:12]==b'WEBP':return '.webp','image/webp'
    return None

def tidy(folder,now=None):
    now=now or time.time()
    for item in (list(folder.iterdir()) if folder.is_dir() else ()):
        try:old=now-(item/'.sent').stat().st_mtime>KEEP_SENT if (item/'.sent').exists() else now-item.stat().st_mtime>KEEP_UNSENT
        except OSError:continue
        if old:shutil.rmtree(item,ignore_errors=True)

def staged(store,device,token):
    """The picture this phone uploaded under this name. Another phone's, or any other file, is never found."""
    gone='That picture is no longer waiting on the computer. Attach it again.'
    if not (isinstance(token,str) and len(token)==16 and all(c in '0123456789abcdef' for c in token)):raise ValueError(gone)
    place=waiting(store,device)/token
    found=[p for p in (place.iterdir() if place.is_dir() else ()) if p.is_file() and not p.name.startswith('.')]
    if len(found)!=1:raise ValueError(gone)
    return found[0]

def voice_ready():
    """Whether a spoken note from the phone can be turned into text here: the optional helper and its two programs."""
    return (HERE/'phone_voice.py').exists() and bool(shutil.which('ffmpeg') and shutil.which('superwhisper'))

# ── What the desktop app asks (through bridge.py) ─────────────────────────────────────────────────────────────────
def home_address():
    """This computer's address on the home network, found without sending anything."""
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1',9));return probe.getsockname()[0]
    except OSError:return ''

def service(*words,timeout=20):
    try:return subprocess.run(['systemctl','--user',*words],capture_output=True,text=True,timeout=timeout)
    except (OSError,subprocess.SubprocessError):return None

def link(state):
    """The address to open on the phone: the owner's own (for example a Tailscale name), else the home network one."""
    if state['address']:return state['address']
    host=home_address() if state['listen']=='lan' else ''
    return f"http://{host}:{state['port']}" if host else ''

def origins(state,port=None):
    """Every address this page may be opened at, each as scheme://host:port. A request must name one of them as its
    Host, and a change must come from that same origin: so a page on another site, or another name pointed at this
    computer, cannot use a paired phone's key. Behind a private link (Tailscale), the owner's own address is the one."""
    port=state['port'] if port is None else port
    found={f'http://127.0.0.1:{port}',f'http://localhost:{port}'}
    if state['address']:
        own=urlsplit(state['address']);found.add(f'{own.scheme}://{own.netloc}'.lower())
    if state['listen']=='lan':
        host=home_address()
        if host:found.add(f'http://{host}:{port}')
    return found

def picture(text):
    """A QR code of the address as a PNG data link, when the qrencode program is installed; else nothing."""
    if not text or not shutil.which('qrencode'):return ''
    try:
        import base64
        drawn=subprocess.run(['qrencode','-t','PNG','-s','6','-m','2','-o','-',text],capture_output=True,timeout=10,check=True).stdout
        return 'data:image/png;base64,'+base64.b64encode(drawn).decode()
    except (OSError,subprocess.SubprocessError):return ''

def status(store):
    state=store.read()
    active=service('is-active',UNIT,timeout=5)
    installed=service('cat',UNIT,timeout=5)
    pairing=state.get('pairing')
    return dict(available=bool(installed and installed.returncode==0),on=bool(active and active.stdout.strip()=='active'),
                listen=state['listen'],address=state['address'],link=link(state),port=state['port'],
                pairing=bool(pairing and pairing['expires']>time.time()),
                devices=[dict(id=d['id'],name=d['name'],created=d['created'],seen=d['seen']) for d in state['devices']])

def handle(data):
    """Requests from the desktop app: op 'phone' with an action."""
    box=store();action=data.get('action')
    if action=='status':return status(box)
    if action in ('enable','disable'):
        done=service('enable' if action=='enable' else 'disable','--now',UNIT)
        if action=='enable':
            running=service('is-active',UNIT,timeout=5)
            if not done or done.returncode or not running or running.stdout.strip()!='active':
                raise ValueError('Phone access could not be started. '+((done.stderr.strip().splitlines() or ['The service is missing.'])[-1] if done else 'The service manager did not answer.'))
        return status(box)
    if action=='pair':
        now=status(box)
        if not now['on']:raise ValueError('Turn phone access on first.')
        return dict(now,code=new_code(box),minutes=CODE_SECONDS//60,qr=picture(now['link']),pairing=True)
    if action=='remove':
        forget(box,data.get('device') or None)
        return status(box)
    if action=='configure':
        listen=data.get('listen');address=str(data.get('address') or '').strip().rstrip('/')
        if listen not in ('local','lan'):raise ValueError('Choose where phones may connect from.')
        if address and not (address.startswith(('http://','https://')) and urlsplit(address).hostname):
            raise ValueError('The address must start with http:// or https://')
        with box.change() as state:
            changed=state['listen']!=listen
            state['listen']=listen;state['address']=address
        if changed:service('try-restart',UNIT)
        return status(box)
    raise ValueError('Unsupported phone request')

# ── What the phone asks ───────────────────────────────────────────────────────────────────────────────────────────
ASK=threading.Lock()        # the desktop's requests are made one at a time; so are these
_needs=dict(at=0,value=[])

def board(**request):
    import bridge
    with ASK:return bridge.handle(request)

def needs():
    """The Guide's findings, as on the desktop's Home page. Looked up at most every ten seconds."""
    import bridge
    if time.time()-_needs['at']>10:
        with ASK:found=bridge.guide(dict(home=True))
        _needs.update(at=time.time(),value=[dict(level=f['level'],title=f['title'],detail=f['detail'],
                                               desk=str(f.get('go') or '').startswith('sign-in-')) for f in found])
    return _needs['value']

def overview():
    import bridge
    summary=board(op='room',action='summary')
    unread={}
    for row in summary['unread']:unread[row['room']]=unread.get(row['room'],0)+row['n']
    rooms=[]
    for r in summary['rooms']:
        held=lambda i:i['state']=='queued' and str(i.get('detail') or '').startswith(HELD)
        stuck=[i for i in r['issues'] if i['state'] not in WORKING or held(i)]
        working=[t['target'].split(' · ')[0] for t in r.get('wakeTargets') or [] if t['state'] in WORKING and not held(t)]
        tasks=len(r['claims'])
        state=(f"{len(stuck)} request{'s' if len(stuck)!=1 else ''} to review" if stuck else 'Working now: '+', '.join(working) if working
               else f"{tasks} task{'s' if tasks!=1 else ''} in progress" if tasks else 'No assistant in this project' if not r.get('responders')
               else 'Latest request answered' if r.get('wakeTargets') else 'Quiet')
        rooms.append(dict(id=r['id'],name=r['name'],unread=unread.get(r['id'],0),last=r.get('last'),status=state,
                          members=r.get('responders') or [],
                          issues=[dict(ticket=i['ticket'],mid=i['mid'],target=i['target'],state=i['state'],detail=i.get('detail') or '',age=i.get('age_seconds')) for i in stuck]))
    rooms.sort(key=lambda r:r['last'] or '',reverse=True)      # most recently active first,
    rooms.sort(key=lambda r:not r['unread'])                   # and anything unread above the rest
    return dict(owner=bridge.owner_name(),needs=needs(),rooms=rooms,refresh=max(4,min(30,int(summary.get('refresh') or 8))))

def messages(room,before=None):
    found=board(op='room',action='history',room=room,**({'before':int(before)} if before else {}))
    return [dict(id=m['id'],name=m['name'],body=m['body'],created=m['created'],kind=m.get('kind','message'),readBy=m.get('readBy') or [],
                 files=[dict(n=n,name=a['name'],size=a['size'],image=bool(a.get('image'))) for n,a in enumerate(m.get('attachments') or [])])
            for m in found]        # the board hands a page out oldest first, as a chat reads

def attachment(room,mid,n):
    """The file a message carries, by its place in that message. Only files the board itself recorded can be reached."""
    found=board(op='room',action='history',room=room,before=int(mid)+1)
    message=next((m for m in found if m['id']==int(mid)),None)
    files=(message or {}).get('attachments') or []
    if not 0<=int(n)<len(files):raise ValueError('That file is not part of this chat.')
    path=Path(files[int(n)]['path'])
    if not path.is_file():raise ValueError('That file is no longer on the computer.')
    return path,files[int(n)]['name'],bool(files[int(n)].get('image'))

STATIC={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),
        '/app.css':('app.css','text/css; charset=utf-8'),'/manifest.webmanifest':('manifest.webmanifest','application/manifest+json'),
        '/icon.png':('icon.png','image/png')}

def page_file(name):
    path=HERE/'phone'/name
    if name=='icon.png' and not path.exists():path=HERE/'src/assets/hive-bee.png'     # from the source folder
    return path

class Phone(BaseHTTPRequestHandler):
    server_version='Hive';sys_version=''
    def log_message(self,*words):pass
    def send(self,code,body,kind='application/json; charset=utf-8',extra=()):
        self.send_response(code)
        for name,value in (('Content-Type',kind),('Content-Length',str(len(body))),('Cache-Control','no-store'),
                           ('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY'),('Referrer-Policy','no-referrer'),
                           ('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),*extra):
            self.send_header(name,value)
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(body)
    def answer(self,value,code=200,extra=()):self.send(code,json.dumps(value,ensure_ascii=False).encode(),extra=extra)
    def refuse(self,code,why):self.answer(dict(error=why),code)
    def latest(self,value,have):
        """Answer a phone that looks again every few seconds. Each answer carries a short mark of its content; a phone
        that already holds exactly this answer says so with that mark and is told only that nothing changed, so an
        open chat does not send the same page of messages over the phone's connection again and again."""
        body=json.dumps(value,ensure_ascii=False).encode();mark=hashlib.sha256(body).hexdigest()[:16]
        if have and hmac.compare_digest(str(have).encode(),mark.encode()):return self.answer(dict(same=True))
        self.send(200,body,extra=[('X-Hive-Mark',mark)])
    def cookie(self):
        for part in (self.headers.get('Cookie') or '').split(';'):
            name,_,value=part.strip().partition('=')
            if name=='hive_phone':return value
        return ''
    def setup(self):
        self.timeout=self.server.deadline       # a connection that sends nothing is closed, not kept
        super().setup()
    def raw(self,limit,into=None,seconds=120):
        """What a change carries, as bytes: returned, or written to a new file (then its size is returned). Its length
        must be stated once, as a plain number, within the limit; a sender that stalls or takes too long is dropped."""
        if self.headers.get('Transfer-Encoding'):raise ValueError(BAD)
        stated=self.headers.get_all('Content-Length') or []
        if len(stated)!=1 or not (stated[0].isascii() and stated[0].isdigit()):raise ValueError(BAD)
        left=size=int(stated[0])
        if size>limit:raise OverflowError
        end=time.monotonic()+seconds;parts=[]
        out=open(into,'xb') if into else None
        try:
            while left:
                piece=self.rfile.read(min(left,65536))
                if not piece or time.monotonic()>end:raise ConnectionError
                left-=len(piece)
                out.write(piece) if out else parts.append(piece)
        finally:
            if out:out.close()
        return size if into else b''.join(parts)
    def body(self):
        """The JSON a change carries; it must be small."""
        value=json.loads(self.raw(200000) or b'{}')
        if not isinstance(value,dict):raise ValueError(BAD)
        return value
    def keep(self,box,device):
        """Take one picture from the phone into its waiting folder. Only what really is a picture is kept, under a
        name made here: the phone's own name for it only supplies the readable part."""
        folder=waiting(box,device);tidy(folder)
        if folder.is_dir() and sum(1 for _ in folder.iterdir())>=WAITING:
            raise ValueError('Too many pictures are waiting. Send or remove some first.')
        token=secrets.token_hex(8);place=folder/token
        place.mkdir(parents=True,mode=0o700)
        try:
            size=self.raw(PICTURE_BYTES,place/'.part')
            with open(place/'.part','rb') as taken:found=picture_kind(taken.read(16))
            if not found:raise ValueError('Only pictures can be attached from the phone (JPEG, PNG, GIF or WebP).')
            given=Path(unquote(self.headers.get('X-Hive-Name') or '')).stem
            name=(''.join(c if c.isalnum() or c in '-_ ' else '_' for c in given)[:60].strip() or 'picture')+found[0]
            os.replace(place/'.part',place/name)
        except BaseException:
            shutil.rmtree(place,ignore_errors=True);raise
        return dict(id=token,name=name,size=size)
    def do_GET(self):self.route()
    def do_POST(self):self.route()
    def route(self):
        url=urlsplit(self.path);query={k:v[0] for k,v in parse_qs(url.query).items()}
        try:
            box=self.server.box
            # Only at an address Hive knows as its own, and changes only from that same origin (scheme included).
            mine={o for o in origins(box.read(),self.server.port) if urlsplit(o).netloc==(self.headers.get('Host') or '').lower()}
            if not mine:
                return self.refuse(403,'Hive does not know this address. On the computer, open App settings, Hive on your phone, and enter the address your phone uses.')
            origin=self.headers.get('Origin')
            if origin is not None and origin.lower() not in mine:return self.refuse(403,'This request did not come from the Hive page.')
            if self.command=='GET' and url.path in STATIC:
                name,kind=STATIC[url.path]
                return self.send(200,page_file(name).read_bytes(),kind)
            if not url.path.startswith('/api/'):return self.refuse(404,'There is nothing at this address.')
            body={}
            if self.command=='POST':
                # A change carries its origin and a header no other site's form can add.
                if origin is None or self.headers.get('X-Hive')!='1':return self.refuse(403,'This request did not come from the Hive page.')
                if url.path not in ('/api/upload','/api/voice'):body=self.body()     # those two are read once the phone is known
            if (self.command,url.path)==('POST','/api/pair'):
                with self.server.pairing:      # attempts are spaced out, without keeping anyone waiting in a queue
                    if time.monotonic()-self.server.paired<self.server.pause:
                        return self.refuse(429,'Wait a moment, then try the code again.')
                    self.server.paired=time.monotonic()
                value=pair(box,body.get('code'),body.get('name'))
                secure='; Secure' if any(o.startswith('https://') for o in mine) else ''
                return self.answer(dict(paired=True),extra=[('Set-Cookie',f'hive_phone={value}; Max-Age={KEY_DAYS*86400}; Path=/; HttpOnly; SameSite=Strict{secure}')])
            device=known(box,self.cookie())
            if not device:return self.refuse(401,'Pair this phone first.')
            ask=(self.command,url.path)
            if ask==('GET','/api/state'):return self.latest(dict(overview(),phone=device['name'],voice=voice_ready()),query.get('have'))
            if ask==('GET','/api/room'):return self.latest(dict(messages=messages(query['id'],query.get('before'))),query.get('have'))
            if ask==('GET','/api/file'):
                path,name,image=attachment(query['room'],query['mid'],query['n'])
                kind=(mimetypes.guess_type(name)[0] if image else None) or 'application/octet-stream'
                safe=''.join(c if c.isalnum() or c in '._- ' else '_' for c in name)
                return self.send(200,path.read_bytes(),kind,[('Content-Disposition',('inline' if image else 'attachment')+f'; filename="{safe}"')])
            if ask==('POST','/api/upload'):return self.answer(self.keep(box,device['id']))
            if ask==('GET','/api/waiting'):
                held=staged(box,device['id'],query['id']).read_bytes()
                return self.send(200,held,picture_kind(held[:16])[1])
            if ask==('POST','/api/unattach'):
                try:shutil.rmtree(staged(box,device['id'],body.get('id')).parent,ignore_errors=True)
                except ValueError:pass                     # already gone
                return self.answer(dict(removed=True))
            if ask==('POST','/api/voice'):
                if not voice_ready():return self.refuse(501,'Voice is not set up on the computer. Your keyboard\'s own microphone key still works.')
                import phone_voice
                spoken=self.raw(VOICE_BYTES)
                return self.answer(dict(text=phone_voice.transcribe(device['id'],spoken,self.headers.get('Content-Type') or '')))
            if ask==('POST','/api/post'):
                text=str(body.get('text') or '').strip();request=str(body.get('request') or uuid.uuid4().hex)[:64]
                chosen=body.get('files') or []
                if not isinstance(chosen,list) or len(chosen)>8:raise ValueError('Send up to eight pictures in one message.')
                paths=[staged(box,device['id'],token) for token in chosen]
                if not text and not paths:raise ValueError('Write a message first.')
                sent=board(op='room',action='post',room=body['room'],value=text,request=request,**(dict(attach=[str(p) for p in paths]) if paths else {}))
                for path in paths:(path.parent/'.sent').touch()        # the board has its own copy now
                return self.answer(sent)
            if ask==('POST','/api/read'):return self.answer(board(op='room',action='mark-room',room=body['room']))
            if ask in (('POST','/api/retry'),('POST','/api/dismiss')):
                return self.answer(board(op='room',action=url.path.rsplit('/',1)[1],room=body['room'],value=body['ticket']))
            if ask==('POST','/api/signout'):
                forget(box,device['id'])
                return self.answer(dict(signedOut=True),extra=[('Set-Cookie','hive_phone=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict')])
            self.refuse(404,'There is nothing at this address.')
        except OverflowError:
            self.refuse(413,'That is too long to send from the phone.')
        except (ValueError,KeyError) as problem:
            self.refuse(400,str(problem) if isinstance(problem,ValueError) else 'Hive did not understand that request.')
        except (TimeoutError,ConnectionError):
            self.close_connection=True
        except Exception:
            self.refuse(500,'Hive on the computer could not do that. Try again.')

class Bounded(ThreadingHTTPServer):
    """At most a set number of connections are served at once; one more is told to come back, not queued."""
    daemon_threads=True
    def process_request(self,request,client_address):
        if not self.slots.acquire(blocking=False):
            try:request.sendall(b'HTTP/1.1 503 Service Unavailable\r\nRetry-After: 2\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
            except OSError:pass
            return self.shutdown_request(request)
        super().process_request(request,client_address)
    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:self.slots.release()

def server(box,host=None,port=None,pause=1.0,deadline=20,limit=16):
    state=box.read()
    made=Bounded((host or ('0.0.0.0' if state['listen']=='lan' else '127.0.0.1'),state['port'] if port is None else port),Phone,bind_and_activate=False)
    made.box=box;made.pairing=threading.Lock();made.pause=pause;made.paired=-pause;made.deadline=deadline
    made.slots=threading.BoundedSemaphore(limit)
    made.server_bind();made.server_activate();made.port=made.server_address[1]
    return made

if __name__=='__main__':
    if sys.argv[1:]!=['serve']:sys.exit(__doc__)
    os.umask(0o077)
    server(store()).serve_forever()
