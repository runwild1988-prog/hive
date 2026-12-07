"""Local recovery controls. Never automatically repeat an uncertain external send."""
import sqlite3
import time

DEFAULTS = dict(read_delay=0, reply_timeout=300, expiry_hours=168, claim_hours=48)

def connect(path):
    db=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA busy_timeout=15000')
    return db

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS room_limits(room TEXT,key TEXT,value INTEGER,PRIMARY KEY(room,key))')
    db.execute('CREATE TABLE IF NOT EXISTS delivery_audit(ticket TEXT,action TEXT,created REAL,detail TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS claim_renewals(room TEXT,claim_id INTEGER,updated REAL,PRIMARY KEY(room,claim_id))')
    db.execute('CREATE TABLE IF NOT EXISTS read_batch(ticket TEXT,mid INTEGER,PRIMARY KEY(ticket,mid))')

def settings(db,room):
    return dict(DEFAULTS,**dict(db.execute('SELECT key,value FROM room_limits WHERE room=?',(room,))))

def save(db,room,data):
    bounds=dict(read_delay=(0,86400),reply_timeout=(60,86400),expiry_hours=(1,8760),claim_hours=(1,8760))
    for key,(lo,hi) in bounds.items():
        value=data.get(key,settings(db,room)[key])
        if type(value) is not int or not lo<=value<=hi:raise ValueError(f'{key} must be {lo}–{hi}')
        db.execute('INSERT OR REPLACE INTO room_limits VALUES(?,?,?)',(room,key,value))

def issues(db,room):
    return [dict(r) for r in db.execute("""SELECT d.ticket,d.mid,d.target,d.state,d.detail,
        max(0,CAST(strftime('%s','now') AS INTEGER)-CAST(strftime('%s',m.created) AS INTEGER)) AS age_seconds
        FROM deliveries d JOIN messages m ON m.room=d.room AND m.id=d.mid
        WHERE d.room=? AND (d.state IN ('unconfirmed','expired','uncertain','failed')
        OR (d.state='queued' AND d.detail!='')) ORDER BY m.created,d.step""",(room,))]

def recover(db,room,ticket,action):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM deliveries WHERE room=? AND ticket=?',(room,ticket)).fetchone()
        if not row or row['state'] not in ('unconfirmed','expired','uncertain','failed','queued'):
            raise ValueError('Delivery changed or is still active. Refresh first.')
        if action=='retry':
            if not db.execute('SELECT 1 FROM connections WHERE room=? AND person=? AND route=?',(room,row['person'],row['route'])).fetchone():
                raise ValueError('Reconnect this chat before retrying')
            config=db.execute('SELECT enabled FROM groupsettings WHERE room=?',(room,)).fetchone()
            if config and not config[0]:raise ValueError('Enable group wakes before retrying')
            state='queued';detail='Manual retry; same delivery ID'
        else:state='dismissed';detail='Dismissed by the owner; history retained'
        db.execute('UPDATE deliveries SET state=?,started=0,detail=? WHERE ticket=?',(state,detail,ticket))
        stamp=time.time()
        db.execute('INSERT INTO delivery_audit VALUES(?,?,?,?)',(ticket,action,stamp,row['state']))
        token=None
        if action=='dismiss':
            import undo
            token=undo.save(db,'dismiss',[ticket,room,stamp])
    return {'ok':True,'undo':token}

def maintain(db):
    now=time.time()
    for (room,) in db.execute('SELECT id FROM rooms').fetchall():
        cfg=settings(db,room)
        # A fresh claim made after this task root is evidence of work, including follow-ups.
        # Scope by room + participant + message order; old/unrelated claims cannot hide a stall.
        working="""EXISTS(SELECT 1 FROM task_claims c
            JOIN messages m ON m.room=c.room AND m.id=c.claim_id
            LEFT JOIN claim_renewals u ON u.room=c.room AND u.claim_id=c.claim_id
            WHERE c.room=deliveries.room AND c.owner=deliveries.person
            AND c.claim_id>deliveries.root
            AND coalesce(u.updated,CAST(strftime('%s',m.created) AS INTEGER))>=?)"""
        cutoff=now-min(cfg['claim_hours'],cfg['expiry_hours'])*3600
        # A claim can arrive after the timeout, and follow-ups share the original root.
        # Recover only our timeout warnings, never ambiguous transport errors or owner decisions.
        db.execute("UPDATE deliveries SET state='waiting',detail='Working on a claimed task; awaiting result' WHERE room=? AND state='unconfirmed' AND detail IN ('Reply or receipt overdue; review before retry','No board reply within 5 minutes') AND ticket NOT LIKE 'read-%' AND "+working,(room,cutoff))
        db.execute("UPDATE deliveries SET detail='Working on a claimed task; awaiting result' WHERE room=? AND state='waiting' AND ticket NOT LIKE 'read-%' AND "+working,(room,cutoff))
        db.execute("UPDATE deliveries SET state='unconfirmed',detail='Reply or receipt overdue; review before retry' WHERE room=? AND state IN ('sending','waiting') AND started<? AND (ticket LIKE 'read-%' OR NOT "+working+")",(room,now-cfg['reply_timeout'],cutoff))
        db.execute("""UPDATE deliveries SET state='expired',detail='Confirmation expired; history retained; review before retry'
            WHERE room=? AND state='unconfirmed' AND started>0 AND started<?""",(room,now-cfg['expiry_hours']*3600))


def reconcile_reads(db):
    db.execute("""UPDATE deliveries SET state='read',detail='' WHERE ticket LIKE 'read-%'
        AND state IN ('queued','waiting','unconfirmed','expired','sending')
        AND EXISTS(SELECT 1 FROM receipts r WHERE r.room=deliveries.room AND r.mid=deliveries.mid AND r.person=deliveries.person)
        AND NOT EXISTS(SELECT 1 FROM read_batch b WHERE b.ticket=deliveries.ticket
            AND NOT EXISTS(SELECT 1 FROM receipts r WHERE r.room=deliveries.room AND r.mid=b.mid AND r.person=deliveries.person))""")


def alert_new(db):
    """One local desktop alert per work delivery; no model or external message."""
    import subprocess
    rows=db.execute("""SELECT ticket FROM deliveries d WHERE ticket NOT LIKE 'read-%'
        AND state IN ('unconfirmed','expired','uncertain','failed')
        AND NOT EXISTS(SELECT 1 FROM delivery_audit a WHERE a.ticket=d.ticket AND a.action='alert')""").fetchall()
    if not rows:return
    try:
        subprocess.run(['notify-send','--app-name=HiveChat','HiveChat: delivery needs review',
                        f'{len(rows)} handoff(s) need review. Open the group’s Delivery issues panel.'],
                       timeout=3,check=True,capture_output=True)
    except (OSError,subprocess.SubprocessError):return
    with db:db.executemany('INSERT INTO delivery_audit VALUES(?,?,?,?)',[(r[0],'alert',time.time(),'Desktop notification') for r in rows])
