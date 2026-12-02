"""Local desktop chat discovery and room-specific wake connections."""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

TRIO='vlogger-team'
try:
    from legacy_local import KNOWN
except ImportError:
    KNOWN=[]

def setup(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='routes'").fetchone():return
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='routes'").fetchone():return
        db.execute("CREATE TABLE routes(id TEXT PRIMARY KEY,provider TEXT,chat TEXT,label TEXT)")
        db.execute("CREATE TABLE connections(room TEXT,person TEXT,route TEXT,profile TEXT,PRIMARY KEY(room,person),UNIQUE(room,route))")
        db.execute("""CREATE TABLE deliveries(ticket TEXT PRIMARY KEY,room TEXT,root INTEGER,mid INTEGER,target TEXT,person TEXT,route TEXT,step INTEGER,state TEXT,started REAL,detail TEXT DEFAULT '',UNIQUE(room,root,step))""")
        for name,person,kind,chat in KNOWN:
            if not db.execute("SELECT 1 FROM members WHERE room=? AND id=?",(TRIO,person)).fetchone():
                continue
            route=kind+':'+chat
            db.execute("INSERT INTO routes VALUES(?,?,?,?)",(route,kind,chat,name))
            if db.execute("SELECT 1 FROM members WHERE room=? AND id=?",(TRIO,person)).fetchone():
                db.execute("INSERT INTO connections VALUES(?,?,?,?)",(TRIO,person,route,name+'.json'))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_wakes'").fetchone():
            db.execute("""INSERT INTO deliveries SELECT w.ticket,c.room,w.root,w.mid,w.target,c.person,c.route,w.step,w.state,w.started,w.detail
                        FROM chat_wakes w JOIN connections c ON c.room=? AND c.profile=w.target||'.json' ORDER BY w.rowid""",(TRIO,))
            db.execute('DROP TABLE chat_wakes')

def catalogue(db):
    known={r['id']:dict(r) for r in db.execute('SELECT * FROM routes')}
    def add(kind,chat,name):
        try:chat=str(uuid.UUID(chat))
        except (TypeError,ValueError,AttributeError):return
        key=kind+':'+chat
        known.setdefault(key,dict(id=key,provider=kind,chat=chat,label=(name or chat).strip()[:100] or chat))
    home=Path.home()
    try:
        with closing(sqlite3.connect((home/'.codex/state_5.sqlite').as_uri()+'?mode=ro',uri=True)) as d:
            for chat,name in d.execute("SELECT id,coalesce(nullif(name,''),title) FROM threads WHERE archived=0 AND agent_role IS NULL AND source NOT LIKE '%subagent%' ORDER BY updated_at DESC"):add('codex',chat,name)
    except sqlite3.Error:pass
    try:
        opendb = home/'.local/share/opencode/opencode.db'
        with closing(sqlite3.connect(opendb.as_uri()+'?mode=ro', uri=True)) as d:
            for chat,title in d.execute("SELECT id,title FROM session_v2 WHERE parent_id IS NULL AND time_archived IS NULL ORDER BY time_updated DESC"):
                if re.fullmatch(r'ses_[A-Za-z0-9]+', chat):
                    key='opencode:'+chat
                    known.setdefault(key,dict(id=key,provider='opencode',chat=chat,label='OpenCode · '+(title or chat)[:80]))
    except sqlite3.Error:pass
    for f in (home/'.claude/sessions').glob('*.json'):
        try:
            s=json.loads(f.read_text());os.kill(s['pid'],0)
            if s.get('name') and Path(s.get('messagingSocketPath','')).is_socket():add('claude',s['sessionId'],s['name'])
        except (OSError,ValueError,KeyError):continue
    for f in (home/'.config/Claude/claude-code-sessions').rglob('local_*.json'):
        try:
            s=json.loads(f.read_bytes())
            if not s.get('isArchived') and s.get('cliSessionId') and s.get('title'):
                add('claude',s['cliSessionId'],s['title'])
        except (OSError,ValueError):continue
    for f in (home/'.config/Grok Bot/sand-client-persistence').glob('*.blob'):
        try:
            key=base64.b32decode((f.stem+'='*(-len(f.stem)%8)).upper()).decode()
            if key.endswith('.roster.last-roster'):
                for s in json.loads(f.read_bytes())['value']['rows']:add('grok',s['id'],s['name'])
        except (ValueError,OSError,KeyError):continue
    return known

def secret_path(state,chat):
    mapping=state/'compatibility.json'
    if mapping.exists():
        name=json.loads(mapping.read_text()).get('webhooks',{}).get(chat)
        if name:
            if Path(name).name!=name or name in ('.','..'):raise ValueError('Invalid compatibility filename')
            return state/name
    return state/('gcr-wake.json' if KNOWN and chat==KNOWN[-1][3] else 'webhook-'+str(uuid.UUID(chat))+'.json')

def set_hook(db,state,route,data):
    item=catalogue(db).get(route)
    if not item or item['provider']!='grok':raise ValueError('Select an existing Grok chat')
    u=urlsplit(data['url'])
    if u.scheme!='https' or u.netloc!='api2.cursor.sh' or not u.path.startswith('/automations/webhook/') or not data.get('key'):raise ValueError('Expected a Grok routine webhook URL and key')
    if not isinstance(data["key"],str) or any(c in data["key"] for c in "\r\n"):raise ValueError("Invalid webhook key")
    target=secret_path(state,item['chat'])
    for p in [state/'gcr-wake.json',*state.glob('webhook-*.json')]:
        if p!=target and p.exists() and json.loads(p.read_text())['url']==data['url']:raise ValueError('That webhook belongs to another chat')
    tmp=state/uuid.uuid4().hex
    tmp.write_text(json.dumps(dict(url=data['url'],key=data['key'])));tmp.chmod(0o600);tmp.replace(target)
    return {'ok':True}

def connections(db,room):
    return [dict(r) for r in db.execute("""SELECT c.*,r.chat,r.provider,m.name AS label FROM connections c JOIN routes r ON r.id=c.route
             JOIN members m ON m.room=c.room AND m.id=c.person WHERE c.room=? ORDER BY c.rowid""",(room,))]

def sync(db,state,room,selected,rollback):
    if not isinstance(selected,list) or len(selected)!=len(set(selected)):raise ValueError('Invalid chat selection')
    catalog=catalogue(db)
    current={r['route']:r for r in connections(db,room)}
    for key in selected:
        if key in current:continue
        item=catalog.get(key)
        if not item:raise ValueError('Chat is no longer available')
        if item['provider']=='grok' and not secret_path(state,item['chat']).exists():raise ValueError('Connect the webhook for '+item['label'])
        db.execute('INSERT OR IGNORE INTO routes VALUES(:id,:provider,:chat,:label)',item)
        person='chat-'+hashlib.sha256(key.encode()).hexdigest()[:24]
        legacy=next((x for x in KNOWN if x[3]==item['chat']),None)
        if legacy:person=legacy[1]
        stored=db.execute('SELECT person FROM connections WHERE route=? ORDER BY rowid LIMIT 1',(key,)).fetchone()
        if stored:person=stored[0]
        label=item['label']
        if db.execute('SELECT 1 FROM members WHERE room=? AND id!=? AND name=? COLLATE NOCASE',(room,person,label)).fetchone():label+=' · '+item['chat'][:8]
        token=secrets.token_urlsafe(32)
        profile='profile-'+uuid.uuid4().hex+'.json'
        rollback.callback((state/profile).unlink,missing_ok=True)
        (state/profile).write_text(json.dumps(dict(room=room,person=person,token=token)))
        db.execute('INSERT INTO members VALUES(?,?,?,1,?) ON CONFLICT(room,id) DO UPDATE SET name=excluded.name,active=1,secret=excluded.secret',(room,person,label,hashlib.sha256(token.encode()).hexdigest()))
        db.execute('INSERT INTO connections VALUES(?,?,?,?)',(room,person,key,profile))
    for key,member in current.items():
        if key in selected:continue
        db.execute("UPDATE members SET active=0,secret=NULL WHERE room=? AND id=?",(room,member['person']))
        db.execute("DELETE FROM connections WHERE room=? AND route=?",(room,key))
        db.execute("UPDATE deliveries SET state='cancelled' WHERE room=? AND route=? AND state IN ('queued','waiting','sending','unconfirmed')",(room,key))
    return [m["profile"] for key,m in current.items() if key not in selected]
