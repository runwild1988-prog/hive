#!/usr/bin/env python3
"""Hive's local JSON boundary. Existing services remain the source of truth."""
import json, os, shutil, sqlite3, sys, subprocess
from pathlib import Path
from contextlib import closing
from types import SimpleNamespace
HOME=Path.home()
HERE=Path(__file__).resolve().parent
CONFIG_HOME=Path(os.environ.get('XDG_CONFIG_HOME') or HOME/'.config')/'hive'
STATE_HOME=Path(os.environ.get('XDG_STATE_HOME') or HOME/'.local/state')/'hive'
# Assistants usually install into the person's own folders, which a desktop launcher's search path can leave out.
OWN_BIN=('.local/bin','bin','.npm-global/bin','.bun/bin','.opencode/bin','.local/share/mise/shims')
os.environ['PATH']=os.pathsep.join(dict.fromkeys((os.environ.get('PATH') or '/usr/bin').split(os.pathsep)+[str(HOME/p) for p in OWN_BIN]))

def engine(variable,bundled,original):
    """Where one engine's code is: named explicitly, else shipped beside this file, else where it was first built."""
    if os.environ.get(variable):return Path(os.environ[variable])
    return HERE/'runtime'/bundled if (HERE/'runtime'/bundled).is_dir() else original

ROOM=engine('HIVE_ROOM_SOURCE','board',HOME/'Work/common-room')
MIND=engine('HIVE_MIND_SOURCE','mind',HOME/'AI Projects/The Hive Mind')
SHIPPED=ROOM.parent==HERE/'runtime' and MIND.parent==HERE/'runtime'
UNITS=('hive-delivery.service','hive-knowledge.timer') if SHIPPED else ('common-room-replies.service','common-room-widget.service','hivedot-sync.timer','hivedot-discovery.timer')

def kept(new,old):
    """A PC that used Hive before it was packaged keeps its data where it already is; everyone else gets the new place."""
    return old if old.exists() and not new.exists() else new

# Shipped engines sit in a read-only place, so a person's settings and data go in their own folders.
if ROOM.parent==HERE/'runtime':
    os.environ.setdefault('COMMON_ROOM_STATE',str(kept(STATE_HOME/'board',HOME/'.local/state/common-room')))
if MIND.parent==HERE/'runtime':
    first=HOME/'AI Projects/The Hive Mind'
    for variable,place in (('HIVEDOT_STATE',kept(STATE_HOME/'knowledge',HOME/'.local/state/hivedot')),('HIVEDOT_CONFIG',kept(CONFIG_HOME/'sources.json',first/'sources.json')),
                           ('HIVEDOT_WORKERS',kept(CONFIG_HOME/'workers.json',first/'workers.json')),('HIVEDOT_DISCOVERY',kept(CONFIG_HOME/'discovery.json',first/'discovery.json'))):
        os.environ.setdefault(variable,str(place))

def active(*units):
    """What the service manager says about each unit, in one question. 'unavailable' when it cannot be asked
    (no systemd for this person, or no answer in time): a page must still open then."""
    try:said=subprocess.run(['systemctl','--user','is-active',*units],capture_output=True,text=True,timeout=5).stdout.split()
    except (OSError,subprocess.SubprocessError):said=[]
    return said if len(said)==len(units) else ['unavailable']*len(units)

def start_services():
    """Turn on message delivery and knowledge refresh for a packaged install. Returns a note when that could not be done."""
    if not SHIPPED or not all(Path('/usr/lib/systemd/user',unit).exists() for unit in UNITS):return ''
    try:
        subprocess.run(['systemctl','--user','enable','--now',*UNITS],capture_output=True,text=True,timeout=20,check=True)
        # Being told "enabled" is not the same as running: look.
        state=subprocess.run(['systemctl','--user','is-active',UNITS[0]],capture_output=True,text=True,timeout=5).stdout.strip() or 'unavailable'
        return '' if state in ('active','activating') else 'Hive is set up, but message delivery is not running yet ('+state+'), so assistants will not be woken. Logging out and in again usually starts it; the Guide shows its state.'
    except (OSError,subprocess.SubprocessError) as exc:
        return 'Hive is set up, but its background services did not start, so assistants will not be woken yet: '+(getattr(exc,'stderr','') or str(exc)).strip()[:300]
sys.path[:0]=[str(ROOM),str(MIND)]

def read_db():
    import hivedot
    db=sqlite3.connect((hivedot.STATE/'hive.db').as_uri()+'?mode=ro',uri=True,timeout=3)
    db.row_factory=sqlite3.Row
    return db

# Where the daily copies go is each PC's own choice (~/.config/hive/backups.json: {"Chat board": folder, "Knowledge index": folder}).
# Without it, Activity simply lists no backups.
def backup_folders():
    try:chosen=json.loads((CONFIG_HOME/'backups.json').read_text())
    except (OSError,ValueError):chosen={}
    patterns={'Chat board':'board-*.db','Knowledge index':'hive-*.zip'}
    return {label:(Path(str(chosen[label])).expanduser(),pattern) for label,pattern in patterns.items() if isinstance(chosen,dict) and chosen.get(label)}
BACKUPS=backup_folders()

def store(path,tables):
    """'missing', 'ok', or 'damaged' (present but not a usable database with the tables Hive needs)."""
    if not path.exists():return 'missing'
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            found={r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    except sqlite3.Error:
        return 'damaged'
    return 'ok' if tables<=found else 'damaged'

def stores():
    import room,hivedot
    return {'board':(room.STATE/'room.db',{'rooms','members','messages'}),'knowledge':(hivedot.STATE/'hive.db',{'docs','search'})}

def owner_name():
    """The name of the person this install belongs to, or '' before setup."""
    import identity
    path,tables=stores()['board']
    if store(path,tables)!='ok':return ''
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        return identity.owner(db)[1]

# Where each assistant's own maker explains installing it, and the maker's install command for Linux.
GET={'claude':('https://code.claude.com/docs/en/setup','curl -fsSL https://claude.ai/install.sh | bash'),
     'codex':('https://github.com/openai/codex','npm install -g @openai/codex'),
     'grok':('https://docs.x.ai/build/overview','curl -fsSL https://x.ai/cli/install.sh | bash')}

def setup_status():
    """Whether this install is ready to use, and which AI assistants are on this computer."""
    import groups
    found={name:(path,store(path,tables)) for name,(path,tables) in stores().items()}
    damaged=[str(path) for path,state in found.values() if state=='damaged']
    return dict(ready=all(state=='ok' for _,state in found.values()),board=found['board'][1],knowledge=found['knowledge'][1],
                owner=owner_name(),database=str(found['board'][0]),
                problem=('Hive found a file it cannot use: '+', '.join(damaged)+'. It may be left over from a setup that did not finish. Nothing has been changed.') if damaged else '',
                ais=[dict(id=key,name=label,found=bool(shutil.which(key)),page=GET.get(key,('',''))[0],command=GET.get(key,('',''))[1]) for key,label in groups.PROVIDERS.items()])

def setup(data):
    """First run: an empty private board under the person's name and an empty knowledge index. Never replaces a working one."""
    import time,hivedot
    found={name:(path,store(path,tables)) for name,(path,tables) in stores().items()}
    damaged=[path for path,state in found.values() if state=='damaged']
    if damaged and not data.get('recover'):
        raise ValueError('Hive found a file it cannot use and has left it alone: '+', '.join(map(str,damaged)))
    if found['board'][1]!='ok' and not (data.get('name') or '').strip():
        raise ValueError('Enter an owner name of 1–80 characters')
    for path in damaged:
        # Kept beside the new one, never deleted: it may hold something its owner wants back.
        aside=path.with_name(f'{path.name}.unreadable-{time.strftime("%Y%m%d-%H%M%S")}')
        os.replace(path,aside)
        for extra in ('-wal','-shm'):
            if Path(str(path)+extra).exists():os.replace(str(path)+extra,str(aside)+extra)
    if found['board'][1]!='ok':
        from bootstrap import create
        create(found['board'][0].parent,data['name'])
    if found['knowledge'][1]!='ok':
        hivedot.STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
        with closing(sqlite3.connect(hivedot.STATE/'hive.db',timeout=15)) as db:
            hivedot.prepare(db)
            import wake_brief
            db.executescript(wake_brief.SCHEMA)
    status=setup_status()
    note=start_services()
    if note:status['warning']=note
    return status

# Each assistant's own sign-in, as its maker's program offers it. Hive never sees the account or a password.
SIGN_IN={'claude':('Claude',['claude','auth','login'])}
TERMINALS=(('xdg-terminal-exec',[]),('ghostty',['-e']),('alacritty',['-e']),('kitty',[]),('foot',[]),('konsole',['-e']),('gnome-terminal',['--']),('xterm',['-e']))

def uses_claude():
    """Does any project here reach Claude: a connected Claude chat, or Claude answering in a group?"""
    path,_=stores()['board']
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
            return bool(db.execute("""SELECT 1 FROM connections c JOIN routes r ON r.id=c.route WHERE r.provider='claude'
                UNION ALL SELECT 1 FROM engines WHERE provider='claude' LIMIT 1""").fetchone())
    except sqlite3.Error:return False

def claude_status():
    """What Claude's own program reports about its sign-in; empty when it is absent or does not answer."""
    if not shutil.which('claude'):return {}
    try:
        status=json.loads(subprocess.run(['claude','auth','status'],capture_output=True,text=True,timeout=10).stdout)
        return status if isinstance(status,dict) else {}
    except (OSError,subprocess.SubprocessError,ValueError,TypeError):return {}

def sign_in(data):
    """Open a terminal window on the assistant's own sign-in. The person signs in there, with its maker, not in Hive."""
    import shlex,time
    name,command=SIGN_IN.get(data.get('provider'),(None,None))
    if not command:raise ValueError('Hive cannot open the sign-in for this assistant')
    program=shutil.which(command[0]);typed=' '.join(command)
    if not program:raise ValueError(name+' is not installed on this computer')
    script=shlex.join([program]+command[1:])+'; echo; echo "You can close this window."; read -r _'
    terminal=next(([shutil.which(t)]+flags for t,flags in TERMINALS if shutil.which(t)),None)
    if not terminal:raise ValueError('Hive found no terminal program to open. Open one yourself and run: '+typed)
    window=terminal+['sh','-c',script]
    quiet=dict(stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    # In a scope of its own the window outlives Hive being closed mid sign-in; without a session manager it is a plain child.
    if shutil.which('systemd-run'):
        scoped=subprocess.Popen([shutil.which('systemd-run'),'--user','--scope','--collect','--quiet','--']+window,**quiet)
        try:failed=scoped.wait(timeout=0.6)!=0
        except subprocess.TimeoutExpired:failed=False
        if not failed:return dict(started=True,name=name,command=typed)
    try:subprocess.Popen(window,**quiet)
    except OSError:raise ValueError('Hive could not open a terminal. Open one yourself and run: '+typed)
    return dict(started=True,name=name,command=typed)

def guide(data):
    """What deserves the person's attention right now, in plain words, each with the place to deal with it."""
    import time
    found=[]
    def add(level,title,detail,go=None,label=None):found.append(dict(level=level,title=title,detail=detail,go=go,label=label))
    status=setup_status()
    if not status['ready']:
        # Nothing exists to inspect yet; say the one thing to do instead of failing.
        add('problem','Hive is not set up yet',status['problem'] or 'Enter your name on the Welcome page and choose Set up Hive. It takes a minute and nothing leaves this computer.')
        if not any(a['found'] for a in status['ais']):
            add('tip','No AI assistant is installed yet','Hive works with '+', '.join(a['name'] for a in status['ais'])+'. You can finish setup first and install one afterwards.')
        return found
    if not any(a['found'] for a in status['ais']):
        add('problem','No AI assistant is installed','Hive works with '+', '.join(a['name'] for a in status['ais'])+'. Each comes from its own maker and needs its own account. Install one, open it once and sign in.','assistants','Show how')
    delivery=active(UNITS[0])[0]
    if delivery!='active':
        add('problem','Messages are not being delivered','The background service that wakes assistants is not running ('+delivery+'). Requests you send will wait until it is started.','Activity','Open Activity')
    rooms=call('summary')['rooms']
    # A Claude chat is woken through Claude's own program; signed out, its requests wait. Say the one thing that fixes it.
    signed_out=lambda item:item['state']=='queued' and str(item.get('detail') or '').startswith('Claude is signed out')
    held=sum(1 for r in rooms for i in r['issues'] if signed_out(i))
    claude=claude_status() if held or uses_claude() else {}
    them=('They are' if held!=1 else 'It is')+' sent by '+('themselves' if held!=1 else 'itself')
    waiting=f'{held} request{"s" if held!=1 else ""} to Claude chats '+('are' if held!=1 else 'is')+' waiting. '
    if held and claude.get('loggedIn') is True:
        add('tip','Claude is signed in again',waiting+them+' within about a minute.')
    elif held or claude.get('loggedIn') is False:
        add('problem' if held else 'tip','Claude is signed out on this computer',(waiting+them+' once you are signed in.' if held else 'Hive cannot wake Claude chats or get Claude\'s answers until you sign in again.')+' Choose Sign in to Claude: a terminal window opens for it.','sign-in-claude','Sign in to Claude')
    else:
        import health
        ends=health.sign_in_ends(claude);left=ends-time.time() if ends else None
        if left is not None and 0<left<=health.SIGN_IN_WARN_DAYS*86400:
            when=f'{int(left//86400)} day{"s" if left>=2*86400 else ""}' if left>=86400 else f'{max(1,int(left//3600))} hour{"s" if left>=7200 else ""}'
            add('tip','Claude sign-in ends in '+when,'After that, Hive cannot wake Claude chats until you sign in again. You can renew it now.','sign-in-claude','Sign in to Claude')
    if not rooms and not data.get('home'):
        add('tip','You have no projects yet','A project is a group of assistants working on one goal.','new','Start a project')
    here=next((r for r in rooms if r['id']==data.get('room')),None)
    words={'waiting':'has not answered yet','unconfirmed':'may not have received it','expired':'never confirmed it','failed':'could not be reached','queued':'is about to be woken','sending':'is being woken'}
    if here:
        late=[t for t in here.get('wakeTargets',[]) if t['state'] in ('unconfirmed','expired','failed')]
        busy=[t for t in here.get('wakeTargets',[]) if t['state'] in ('waiting','queued','sending') and not signed_out(t)]
        for t in late:
            add('problem',t['target'].split(' · ')[0]+' '+words[t['state']],'The latest request in '+here['name']+' did not get through for certain. That assistant\'s app may be closed or signed out. You can retry or dismiss it.','Activity','Open Activity')
        if busy and not late:
            add('tip','Working: '+', '.join(t['target'].split(' · ')[0] for t in busy),'The latest request in '+here['name']+' was delivered and no answer is in yet. Long work can take several minutes.')
        if here['id'] not in room_projects():
            add('tip',here['name']+' is not connected to shared knowledge','Its messages are not searchable in Knowledge, and its assistants get no background with each request.','settings','Open group settings')
    elsewhere=sum(1 for r in rooms if r is not here for i in r['issues'] if not signed_out(i))
    if elsewhere and not data.get('home'):   # the Home page lists these per project itself
        add('tip',f'{elsewhere} older request{"s" if elsewhere!=1 else ""} never got an answer','They are in other projects. Activity lists them; you can retry them or dismiss them all at once.','Activity','Open Activity')
    stale=[c for r in rooms for c in r['claims'] if c.get('stale')]
    if stale:
        add('tip',f'{len(stale)} task{"s" if len(stale)!=1 else ""} had no update for a long time','For example "'+stale[0]['title'][:80]+'" ('+stale[0]['name'].split(' · ')[0]+'). Close the ones that are done or abandoned.','Activity','See tasks')
    for label,(folder,pattern) in BACKUPS.items():
        try:latest=max((p.stat().st_mtime for p in folder.glob(pattern)),default=None)
        except OSError:latest=None
        if latest is None or time.time()-latest>2*86400:
            add('tip',label+' has no recent backup','The last copy in '+str(folder)+(' is more than two days old.' if latest else ' was not found.'),'Activity','See backups')
    return sorted(found,key=lambda f:f['level']!='problem')[:8]

ASSISTANTS={'claude':'Claude Code','codex':'Codex'}     # the assistants that can take a connector

def claude_folders():
    """The folder each Claude Code chat works in, by chat ID. The records are read once for a whole page of chats;
    they can be several megabytes together."""
    found={}
    for record in (HOME/'.config/Claude/claude-code-sessions').rglob('local_*.json'):
        try:data=json.loads(record.read_bytes())
        except (OSError,ValueError):continue
        if not isinstance(data,dict) or not data.get('cwd'):continue
        for chat in (data.get('cliSessionId'),str(data.get('sessionId') or '').removeprefix('local_')):
            if chat:found.setdefault(chat,data['cwd'])
    for record in (HOME/'.claude/sessions').glob('*.json'):
        try:data=json.loads(record.read_bytes())
        except (OSError,ValueError):continue
        if isinstance(data,dict) and data.get('sessionId') and data.get('cwd'):found.setdefault(data['sessionId'],data['cwd'])
    return found

def chat_folder(provider,chat,known=None):
    """The folder a chat works in. Claude Code keeps its connectors per folder; Codex keeps one list for all its chats."""
    if provider!='claude':return None
    return (claude_folders() if known is None else known).get(chat)

def registered(provider,name,folder):
    """Which Hive connection a connector of this name uses in that assistant's own settings: '' when there is none, None when that cannot be read."""
    try:
        if provider=='claude':
            settings=json.loads((HOME/'.claude.json').read_text())
            entry=(((settings.get('projects') or {}).get(folder or '') or {}).get('mcpServers') or {}).get(name) or (settings.get('mcpServers') or {}).get(name)
        elif provider=='codex':
            import tomllib
            entry=(tomllib.loads((HOME/'.codex/config.toml').read_text()).get('mcp_servers') or {}).get(name)
        else:return None
    except FileNotFoundError:return ''
    except (OSError,ValueError):return None
    if not entry:return ''
    args=[str(a) for a in entry.get('args') or []]
    return args[args.index('--profile')+1] if '--profile' in args[:-1] else 'something else'

def connectors(room_id):
    """For each chat in a group: whether its assistant has Hive's tools and rules (the MCP connector), and what connecting it would change."""
    import room,shlex
    server=HERE/'mcp_server.py'
    with closing(sqlite3.connect((room.STATE/'room.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        rows=db.execute("SELECT r.label,r.provider,c.profile,r.chat,c.person FROM connections c JOIN routes r ON r.id=c.route WHERE c.room=? ORDER BY r.label",(room_id,)).fetchall()
    found=[]
    folders=claude_folders() if any(row[1]=='claude' for row in rows) else {}
    for label,provider,profile,chat,person in rows:
        start=[sys.executable,str(server),'--profile',str(room.STATE/profile)]
        name='hive-'+room_id[:8]
        # Both assistants take the same form: a name, then the command that starts the server.
        command={'claude':f'claude mcp add {name} -- {shlex.join(start)}','codex':f'codex mcp add {name} -- {shlex.join(start)}'}.get(provider)
        item=dict(chat=label,person=person,provider=provider,command=command,server=shlex.join(start),name=name,start=start,state='unsupported',can=False,why='',reach='',folder=None)
        if provider in ASSISTANTS:
            folder=item['folder']=chat_folder(provider,chat,folders)
            has=registered(provider,name,folder)
            item['state']='unknown' if has is None else 'no' if not has else 'connected' if has==start[-1] else 'other'
            item['reach']=('every Claude Code chat opened in '+folder) if provider=='claude' and folder else 'every Codex chat on this computer' if provider=='codex' else ''
            item['why']=('' if shutil.which(provider) else ASSISTANTS[provider]+' is not installed on this computer.') or \
                        ('Open that chat once, so Hive can see which folder it works in.' if provider=='claude' and not (folder and Path(folder).is_dir()) else '')
            item['can']=not item['why']
        found.append(item)
    return dict(available=server.is_file(),chats=found)

def connect(data,on=True):
    """Add Hive's connector to one chat's assistant, or take it out again. Only ever run because the person chose it in the app."""
    chat=next((c for c in connectors(data.get('room',''))['chats'] if c['person']==data.get('person')),None)
    if not chat:raise ValueError('That chat is not in this project')
    if not chat['can']:raise ValueError(chat['why'] or 'This assistant cannot take a connector; Hive still wakes it.')
    label=ASSISTANTS[chat['provider']]
    if on and chat['state']=='connected':return dict(state='connected',chat=chat['chat'],changed=False)
    if not on and chat['state']=='no':return dict(state='no',chat=chat['chat'],changed=False)
    if chat['state']=='other':
        raise ValueError(f'{label} already has a Hive connector for this project that belongs to another chat ({chat["reach"]} share one). Disconnect that chat first.' if on
                         else f'The connector {label} has for this project belongs to another chat. Disconnect it from that chat.')
    scope=['-s','local'] if chat['provider']=='claude' else []
    command=[chat['provider'],'mcp','add',*scope,chat['name'],'--',*chat['start']] if on else [chat['provider'],'mcp','remove',*scope,chat['name']]
    try:done=subprocess.run(command,cwd=chat['folder'] or None,capture_output=True,text=True,timeout=45)
    except (OSError,subprocess.SubprocessError) as exc:raise ValueError(f'{label} could not be reached: {exc}')
    after=registered(chat['provider'],chat['name'],chat['folder'])
    state='unknown' if after is None else 'no' if not after else 'connected' if after==chat['start'][-1] else 'other'
    if done.returncode or state!=('connected' if on else 'no'):
        raise ValueError(f'{label} did not confirm the change: '+((done.stderr or done.stdout).strip()[-300:] or 'no answer'))
    return dict(state=state,chat=chat['chat'],changed=True,reach=chat['reach'],assistant=label)

def call(action,**fields):
    """One board command as the owner. Chat profiles are never accepted from the app."""
    import room
    opts=dict(profile=None,action=action,room=room.TRIO,sender='',value='',request=None,to_chat='',attach=[],evidence='',supersedes=None,before=None)
    opts.update({k:v for k,v in fields.items() if k in opts and k not in ('profile','action','sender')})
    return room.run(SimpleNamespace(**opts))

def room_projects():
    """Which knowledge project each chat group is indexed under (a group's name can differ from its project)."""
    import hivedot,room_settings
    return {r['room']:r['project'] for r in room_settings.read(hivedot.CONFIG)}

def project_for(data):
    project=(data.get('project') or '').strip()
    if project or not data.get('room'):return project
    return room_projects().get(data['room'],'')

def start_project(data):
    """Create a group, enroll it for shared knowledge and optionally send the first request."""
    import room,hivedot,enrollment
    name=(data.get('name') or '').strip();goal=(data.get('goal') or '').strip();folder=(data.get('folder') or '').strip()
    path=None
    if folder:
        path=Path(folder).expanduser()
        if not path.is_absolute():raise ValueError('Give the project folder as a full path, such as /home/you/Projects/name')
        if path.exists() and not path.is_dir():raise ValueError('The project folder path is a file, not a folder')
    absent=[room.groups.PROVIDERS[p] for p in data.get('providers') or [] if p in room.groups.PROVIDERS and not shutil.which(p)]
    if absent:raise ValueError(' and '.join(absent)+(' is' if len(absent)==1 else ' are')+' not installed on this computer, so it could not answer. Install it and sign in once, or pick another assistant.')
    with closing(room.health.connect(room.STATE/'room.db')) as db:
        room.groups.setup(db);refresh=room.groups.refresh_seconds(db)
    created=call('new-chat',value=json.dumps(dict(name=name,providers=data.get('providers') or [],existing=data.get('existing') or [],
                                                 enabled=True,maxturns=3,refresh=refresh,limits={})))
    notes=[]
    try:enrollment.enroll(hivedot.CONFIG,room.STATE/'room.db',created['room'],created['name'])
    except (OSError,ValueError) as exc:notes.append('Shared knowledge was not connected: '+str(exc))
    if path:
        try:
            path.mkdir(parents=True,exist_ok=True)
            enrollment.enroll_folder(hivedot.CONFIG,path,created['room'],created['name'])
        except (OSError,ValueError) as exc:notes.append('The project folder was not set up: '+str(exc))
    text=goal+('\n\nProject folder: '+str(path) if goal and path else '')
    if text and data.get('kickoff'):
        try:
            created['kickoff']=call('post',room=created['room'],value=text,request='kickoff-'+created['room'])['id']
            text=''
        except ValueError as exc:notes.append('The first message was not sent ('+str(exc)+'). It is waiting in the message box.')
    created['draft']=text
    if notes:created['warning']='Project created. '+' '.join(notes)
    return created

def handle(data):
    op=data.get('op')
    if op=='heretic':
        import heretic
        return heretic.handle(data)
    if op=='setup-status':
        return setup_status()
    if op=='sign-in':
        return sign_in(data)
    if op=='phone':
        import phone
        return phone.handle(data)
    if op=='setup':
        return setup(data)
    if op=='connectors':
        return connectors(data.get('room',''))
    if op in ('connect','disconnect'):
        return connect(data,on=op=='connect')
    if op=='guide':
        import room
        return guide(data)
    if op in ('room','hook','enroll'):import room
    if op not in ('room','hook'):import hivedot
    if op=='context':
        return dict(projects=room_projects(),owner=owner_name())
    if op=='start-project':
        return start_project(data)
    if op=='dismiss-expired':
        summary=call('summary');done=0;tokens=[]
        for group in summary['rooms']:
            if data.get('room') and group['id']!=data['room']:continue
            for issue in group['issues']:
                if issue['state']=='expired':
                    tokens.append(call('dismiss',room=group['id'],value=issue['ticket']).get('undo'));done+=1
        return dict(dismissed=done,undo=[t for t in tokens if t])
    if op=='briefs':
        import room
        return call('brief-list',room=data['room'])
    if op=='brief-open':
        # The board hands a long brief out in parts; the editor needs all of one revision.
        import room
        text,offset,first='',0,None
        while offset is not None:
            part=call('brief-read',room=data['room'],value=json.dumps(dict(id=data['id'],offset=offset,limit=20000,**({'revision':first['revision']} if first else {}))))
            first=first or part;text+=part['text'];offset=part['next_offset']
        return dict(id=first['id'],title=first['title'],revision=first['revision'],characters=first['characters'],text=text)
    if op in ('brief-save','brief-ask'):
        import room,hashlib
        title=(data.get('title') or '').strip()
        if op=='brief-save':
            brief=dict(title=title,body=data.get('body') or '')
            if data.get('id'):brief.update(id=data['id'],base_revision=data.get('base_revision'))
            value=json.dumps(brief,ensure_ascii=False,sort_keys=True)
            # The same save sent twice is one revision, not two.
            saved=call('brief-save',room=data['room'],value=value,request='app-'+hashlib.sha256(value.encode()).hexdigest()[:40])
            saved=dict(saved,characters=len(brief['body']))
        else:
            saved=dict(id=data['id'],revision=int(data['revision']),characters=int(data.get('characters') or 0))
        if op=='brief-ask' or data.get('ask'):
            # The request names the exact revision, so later edits do not change what was asked for.
            ask=(f'Please work from the brief "{title}" (brief {saved["id"]}, revision {saved["revision"]}, {saved["characters"]:,} characters). '
                 'Read all of it before you start: with the Hive connector use hive_brief_read; from a terminal use brief-read --value '
                 +json.dumps(json.dumps(dict(id=saved['id'],revision=saved['revision'])))+' and continue from next_offset until there is none.')
            try:saved['asked']=call('post',room=data['room'],value=ask,request=f'brief-{saved["id"]}-{saved["revision"]}')['id']
            except ValueError as exc:saved['warning']='The brief is saved, but the request to the team was not sent: '+str(exc)
        return saved
    if op=='undo':
        # Takes back a mark-as-read or a dismissal made in the last ten minutes. It never sends anything again.
        tokens=data.get('tokens') or []
        if not isinstance(tokens,list) or not tokens or len(tokens)>1000 or not all(isinstance(t,str) for t in tokens):raise ValueError('Nothing to undo')
        restored=late=0
        for token in tokens:
            try:restored+=call('undo',value=token)['restored']
            except ValueError:late+=1
        if late==len(tokens):raise ValueError('That can no longer be undone: it was more than ten minutes ago, or something changed since.')
        return dict(restored=restored,late=late)
    if op=='room':
        action=data.get('action')
        allowed={'summary','history','inbox','search','settings','configure','new-chat','preview','invite','mark-all','mark-room','ack','post','update','claim','renew','finish','release','retry','dismiss','delete','team'}
        if action not in allowed:raise ValueError('Unsupported room action')
        result=call(action,**{'room':data.get('room',room.TRIO),**{k:v for k,v in data.items() if k not in ('op','action','room')}})
        if action=='new-chat':
            try:
                import hivedot
                from enrollment import enroll
                enroll(hivedot.CONFIG,room.STATE/'room.db',result['room'],result['name'])
            except (OSError,ValueError,ImportError) as exc:
                result['warning']='Group created, but knowledge enrollment needs attention: '+str(exc)
        return result
    if op=='hook':
        import directory
        with closing(room.health.connect(room.STATE/'room.db')) as db:
            return directory.set_hook(db,room.STATE,data['route'],dict(url=data['url'],key=data['key']))
    if op=='knowledge':
        with closing(read_db()) as db:
            query=data.get('query','').strip();project=project_for(data)
            if data.get('browse') and project and not query and not data.get('tools'):
                # Notes and capability cards first: they are what a person wrote down on purpose.
                return [dict(title=r['ref'],ref=r['ref'],body=r['body'],project=r['project'],kind=r['kind']) for r in db.execute("""SELECT ref,substr(body,1,1200) body,project,
                    CASE WHEN source='notes' THEN 'Note' WHEN source LIKE '% capability' THEN 'Capability' WHEN ref LIKE project||' #%' THEN 'Message' ELSE 'File' END kind
                    FROM docs WHERE project=? AND NOT EXISTS(SELECT 1 FROM note_revisions WHERE old_ref=docs.ref)
                    ORDER BY (source='notes') DESC,(source LIKE '% capability') DESC,id DESC LIMIT 100""",(project,))]
            if data.get('tools'):
                if query:
                    return [dict(title=r['tool'],body=r['details'],ref=r['tool'],cached=r['cached']) for r in hivedot.software.matches(db,query,limit=60)]
                return [dict(title=r['ref'],ref=r['ref'],body=r['body'],project=r['project']) for r in db.execute("SELECT ref,substr(body,1,900) body,project FROM docs WHERE source='Installed software' OR source LIKE 'Host tools · %' ORDER BY ref LIMIT 100")]
            if query:
                exact,partial=hivedot.find(db,query,project,40,only=project if data.get('browse') else '')
                return [dict(project=r[0],ref=r[1],title=r[1],body=r[3],cached=bool(r[2]),partial=i>=len(exact)) for i,r in enumerate(exact+partial)]
            rows=db.execute('SELECT project,count(*) n,sum(source=\'notes\') notes FROM docs GROUP BY project').fetchall()
            project_rooms=room_projects()
            groups=set(project_rooms.values())
            rows.sort(key=lambda r:(r['project'] not in groups,-r['n'],r['project'].casefold()))
            return [dict(title=r['project'],project=r['project'],group=r['project'] in groups,rooms=[rid for rid,project in project_rooms.items() if project==r['project']],ref='',
                         body=f"{r['n']} records"+(f" · {r['notes']} notes" if r['notes'] else '')) for r in rows]
    if op=='document':
        with closing(read_db()) as db:
            row=db.execute('SELECT project,ref,body FROM docs WHERE ref=? LIMIT 1',(data['ref'],)).fetchone()
            if not row:raise ValueError('This record is no longer indexed')
            return dict(row)
    if op=='enroll':
        with closing(room.health.connect(room.STATE/'room.db')) as db:
            row=db.execute('SELECT name FROM rooms WHERE id=?',(data['room'],)).fetchone()
        if not row:raise ValueError('Unknown group')
        from enrollment import enroll
        enroll(hivedot.CONFIG,room.STATE/'room.db',data['room'],row[0])
        return dict(ok=True)
    if op=='brief-settings':
        import room_settings
        rows=room_settings.read(hivedot.CONFIG)
        current=next((r for r in rows if r['room']==data.get('room')),None)
        if not current:return dict(available=False)
        if data.get('update'):
            if type(data.get('enabled')) is not bool or type(data.get('limit')) is not int:raise ValueError('Choose valid briefing settings')
            room_settings.update(hivedot.CONFIG,data['room'],data['enabled'],data['limit'])
            current=next(r for r in room_settings.read(hivedot.CONFIG) if r['room']==data['room'])
        return dict(available=True,**current)
    if op=='note':
        text=data.get('text','').strip()
        if not text or len(text)>4000:raise ValueError('Use 1–4000 characters for a note')
        project=project_for(data)
        if not project:raise ValueError('Choose a project before saving a note')
        with closing(sqlite3.connect((hivedot.STATE/'hive.db').as_uri()+'?mode=rw',uri=True,timeout=15)) as db:
            ref=hivedot.add_note(db,project,owner_name() or 'Owner',text,data.get('evidence',''),None)
        return dict(ref=ref)
    if op=='health':
        with closing(read_db()) as db:
            sources=[dict(r) for r in db.execute('SELECT source,last_ok,error FROM health ORDER BY error IS NULL,source')]
        statuses=[dict(name=unit,state=state) for unit,state in zip(UNITS,active(*UNITS))]
        backups=[]
        for label,(folder,pattern) in BACKUPS.items():
            try:found=sorted(folder.glob(pattern),key=lambda p:p.stat().st_mtime)
            except OSError:found=[]
            backups.append(dict(name=label,latest=int(found[-1].stat().st_mtime) if found else None,kept=len(found),folder=str(folder)))
        return dict(sources=sources,services=statuses,backups=backups)
    if op=='workers':
        import worker_settings
        # Each PC lists its own checking jobs; a new install has none.
        # The part that runs a job is not in the packaged app yet, so a packaged install offers none rather than jobs that cannot run.
        import importlib.util
        able=importlib.util.find_spec('workers') is not None
        names=[n for n in worker_settings.names() if n!='bee-health'] if able else []
        reports=[]
        with closing(read_db()) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='worker_results'").fetchone():
                reports=[dict(r,report=json.loads(r['report'])) for r in db.execute("SELECT room,worker,request,report FROM worker_results WHERE worker!='bee-health' ORDER BY rowid DESC LIMIT 60")]
        jobs=[(n,worker_settings.load(n)) for n in names]       # each job's settings are read once
        return dict(catalog=[dict(name=n,rooms=job.get('rooms',[]),needsMedia=not job.get('host') and job.get('kind')!='file-inventory') for n,job in jobs],reports=reports,available=able)
    if op=='worker-run':
        import worker_settings,importlib.util
        if importlib.util.find_spec('workers') is None:raise ValueError('Checking jobs are not part of this version of Hive yet.')
        name=data['name']
        if name=='bee-health' or name not in worker_settings.names():raise ValueError('Worker is not part of Hive')
        media=data.get('media','')
        if name=='video-export-qa' and media.startswith('/'):
            path=Path(media)
            if path.suffix.lower()!='.json' or path.stat().st_size>131072:raise ValueError('Choose a handoff JSON file smaller than 128 KiB')
            media=path.read_text()
        import workers
        return workers.run(hivedot.STATE,data['room'],name,data['request'],media=media)
    raise ValueError('Unsupported Hive request')

if __name__=='__main__':
    os.umask(0o077)
    try:print(json.dumps(handle(json.load(sys.stdin)),ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({'error':str(exc)},ensure_ascii=False));sys.exit(1)
