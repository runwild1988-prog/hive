import identity
"""Common Room conversation settings, AI membership, and durable turn queue."""
import health
import json
import sqlite3
from contextlib import ExitStack
import directory
import audience
import uuid

PROVIDERS = {"codex":"GPT (Codex)", "claude":"Claude Code", "grok":"Grok Build"}

def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS post_threads(room TEXT,mid INTEGER,root INTEGER,PRIMARY KEY(room,mid))")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='turns'").fetchone():
        return
    db.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS groupsettings(room TEXT PRIMARY KEY,enabled INTEGER NOT NULL DEFAULT 1,maxturns INTEGER NOT NULL DEFAULT 3);
    CREATE TABLE IF NOT EXISTS engines(room TEXT,person TEXT,provider TEXT,PRIMARY KEY(room,person),UNIQUE(room,provider));
    CREATE TABLE IF NOT EXISTS turns(room TEXT,root INTEGER,step INTEGER,person TEXT,state TEXT,detail TEXT DEFAULT '',PRIMARY KEY(room,root,step));
    COMMIT;
    """)

def refresh_seconds(db):
    row=db.execute("SELECT value FROM preferences WHERE key='refresh'").fetchone()
    return row[0] if row else 8

def info(db,room):
    config=db.execute("SELECT enabled,maxturns FROM groupsettings WHERE room=?",(room,)).fetchone()
    members=db.execute("SELECT e.provider,m.name FROM engines e JOIN members m ON m.room=e.room AND m.id=e.person WHERE e.room=? ORDER BY e.rowid",(room,)).fetchall()
    last=db.execute("""SELECT m.name,t.state,t.detail FROM turns t JOIN members m ON m.room=t.room AND m.id=t.person
                       WHERE t.room=? ORDER BY t.rowid DESC LIMIT 8""",(room,)).fetchall()
    linked=directory.connections(db,room)
    if linked:
        last=db.execute("SELECT target AS name,state,detail FROM deliveries WHERE room=? ORDER BY mid DESC,step DESC LIMIT 8",(room,)).fetchall()
    return dict(limits=health.settings(db,room),enabled=bool(config[0]) if config else True,maxturns=config[1] if config else 3,
                existing=[m["route"] for m in linked],names=[m["label"] for m in linked],participant_names=[m["label"] for m in participants(db,room)],providers=[m[0] for m in members],activity=[dict(row) for row in last],refresh=refresh_seconds(db))

def configure(db,state,room,data,new=False):
    linked=data.get("existing",[] if new else [m["route"] for m in directory.connections(db,room)])
    selected=data["providers"]
    if not isinstance(selected,list) or any(p not in PROVIDERS for p in selected) or len(set(selected))!=len(selected):
        raise ValueError("Choose available AI providers")
    if type(data['maxturns']) is not int or not 1<=data['maxturns']<=12 or type(data['enabled']) is not bool:
        raise ValueError("Choose 1–12 turns per request")
    if type(data['refresh']) is not int or not 2<=data['refresh']<=120:
        raise ValueError("Refresh must be 2–120 seconds")
    with ExitStack() as rollback:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if new:
                name=data['name'].strip()
                if not name or len(name)>80 or not (selected or linked): raise ValueError("Name the chat and choose at least one AI")
                room=uuid.uuid4().hex
                db.execute("INSERT INTO rooms VALUES(?,?)",(room,name))
                db.execute("INSERT INTO members VALUES(?,?,?,1,NULL)",(room,*identity.owner(db)))
            elif not db.execute("SELECT 1 FROM rooms WHERE id=?",(room,)).fetchone(): raise ValueError("Unknown group")
            removed=directory.sync(db,state,room,linked,rollback)
            for provider,label in PROVIDERS.items():
                person="room-ai-"+provider
                if provider in selected:
                    db.execute("INSERT OR IGNORE INTO engines VALUES(?,?,?)",(room,person,provider))
                    db.execute("INSERT INTO members VALUES(?,?,?,1,NULL) ON CONFLICT(room,id) DO UPDATE SET active=1",(room,person,label))
                else:
                    db.execute("DELETE FROM engines WHERE room=? AND person=?",(room,person))
                    db.execute("UPDATE members SET active=0 WHERE room=? AND id=?",(room,person))
            health.save(db,room,data.get("limits",{}))
            if health.settings(db,room)['read_delay']==0:
                db.execute("UPDATE deliveries SET state='cancelled',detail='Awareness deferred to next work wake' WHERE room=? AND ticket LIKE 'read-%' AND state='queued'",(room,))
            db.execute("INSERT OR REPLACE INTO preferences VALUES('refresh',?)",(data['refresh'],))
            db.execute("INSERT OR REPLACE INTO groupsettings VALUES(?,?,?)",(room,int(data['enabled']),data['maxturns']))
            db.execute("UPDATE deliveries SET state='cancelled' WHERE room=? AND state='queued' AND ?=0",(room,int(data['enabled'])))
            db.execute("""UPDATE turns SET state='cancelled' WHERE room=? AND state='queued' AND
                     (?=0 OR person NOT IN (SELECT person FROM engines WHERE room=?))""",
                     (room,int(data['enabled']),room))
        rollback.pop_all()
    for profile in removed:
        (state/profile).unlink(missing_ok=True)
    return dict(room=room,name=db.execute("SELECT name FROM rooms WHERE id=?",(room,)).fetchone()[0])

def participants(db,room):
    native=directory.connections(db,room)
    helpers=[dict(person=r[0],label=r[2],aliases=[r[1],PROVIDERS[r[1]].split()[0]],provider=r[1])
             for r in db.execute("SELECT e.person,e.provider,m.name FROM engines e JOIN members m ON m.room=e.room AND m.id=e.person WHERE e.room=? AND m.active=1 ORDER BY e.rowid",(room,))]
    return native+helpers

def schedule(db,room,mid,sender,body,root=None):
    import existing
    existing.posted(db,room,mid,sender,'',body,root_hint=root)


def mark_all(db,unread,only_room=None):
    import undo
    me=identity.owner_id(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        ctx={"me":me,"room":only_room}
        clause=unread+(" AND m.room=:room" if only_room else "")
        added=[(r[0],r[1],me) for r in db.execute("SELECT m.room,m.id FROM messages m WHERE "+clause,ctx)]
        db.executemany("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",added)
        token=undo.save(db,'read',added) if added else None
        health.reconcile_reads(db)
    return dict(marked=len(added),undo=token)
