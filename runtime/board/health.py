"""Local recovery controls. Never automatically repeat an uncertain external send."""
import sqlite3
import time

DEFAULTS = dict(read_delay=0, reply_timeout=300, expiry_hours=168, claim_hours=48)

# A Claude chat is woken through Claude's own program, whose sign-in ends by itself after some weeks.
# A wake stopped by the sign-in check before the relay starts was never sent, so it waits and goes out after the next
# sign-in (SIGN_IN). A relay that started and then reported a sign-in problem is not proof of that: it stays unconfirmed
# for the owner to retry (SIGN_IN_OLD) and is never re-queued automatically.
SIGN_IN='Claude is signed out on this computer; waiting to send. Open a terminal and run: claude auth login'
SIGN_IN_OLD='Claude sign-in expired; run claude auth login, then retry this wake'
SIGN_IN_WARN_DAYS=3
# A chat that was busy can answer several requests in one post, filed under the ticket of one of them. It may name the
# other requests that post fully answers (post --covers). Only requests named that way are closed: a read receipt or a
# later reply is never taken as proof that an older request was answered. The covering reply is kept in delivery_audit.
COVERED='Answered in #'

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
    # Keep dispatcher polls and reply checks bounded as completed history grows.
    db.execute('CREATE INDEX IF NOT EXISTS delivery_audit_ticket_action ON delivery_audit(ticket,action)')
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deliveries'").fetchone():
        db.execute('CREATE INDEX IF NOT EXISTS deliveries_state_route ON deliveries(state,route)')
        db.execute('CREATE INDEX IF NOT EXISTS deliveries_room_person_state ON deliveries(room,person,state)')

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
        db.execute("""UPDATE deliveries SET state='expired',detail='Claude stayed signed out too long; never sent; review before retry'
            WHERE room=? AND state='queued' AND detail=? AND EXISTS(SELECT 1 FROM messages m WHERE m.room=deliveries.room AND m.id=deliveries.mid
            AND CAST(strftime('%s',m.created) AS INTEGER)<?)""",(room,SIGN_IN,now-cfg['expiry_hours']*3600))
        # Requests held by the sign-in are never merged or dropped: each has its own root, and a later wake to the same
        # chat does not carry the earlier ones (it shows its own request and at most ten recent unread messages).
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


def cover(db,room,person,tickets,mid):
    """Close the open work requests that this chat names as answered by its reply #mid. Returns the tickets closed."""
    if len(tickets)>10:raise ValueError('Name at most 10 requests in --covers')
    closed=[]
    for ticket in tickets:
        row=db.execute('SELECT person,state FROM deliveries WHERE room=? AND ticket=?',(room,ticket)).fetchone()
        if not row or row['person']!=person or not ticket.startswith('wake-'):
            raise ValueError('--covers accepts only this chat\u2019s own work requests in this group')
        # Already answered or covered: nothing to do. An owner dismissal is the owner's decision and stays.
        if row['state'] not in ('waiting','sending','unconfirmed','expired','queued'):continue
        db.execute("UPDATE deliveries SET state='replied',detail=? WHERE ticket=?",(COVERED+str(mid),ticket))
        db.execute('INSERT INTO delivery_audit VALUES(?,?,?,?)',(ticket,'covered',time.time(),str(mid)))
        closed.append(ticket)
    return closed

def remember_covers(db,ticket,tickets):
    """Keep what a reply asked to cover, so that a repeat of the same post can be told from a changed one."""
    if tickets:db.execute('INSERT INTO delivery_audit VALUES(?,?,?,?)',(ticket,'covers',time.time(),','.join(tickets)))

def requested_covers(db,ticket):
    """The normalized --covers list stored with the reply to this ticket; empty when it named none."""
    row=db.execute("SELECT detail FROM delivery_audit WHERE ticket=? AND action='covers' ORDER BY rowid DESC LIMIT 1",(ticket,)).fetchone()
    return row[0] if row else ''

def covered_by(db,room,ticket):
    """The reply that a chat named as answering this request, or None. Not the same as the request's own reply."""
    row=db.execute("SELECT state,detail FROM deliveries WHERE room=? AND ticket=?",(room,ticket)).fetchone()
    if not row or row['state']!='replied' or not (row['detail'] or '').startswith(COVERED):return None
    try:return int(row['detail'][len(COVERED):])
    except ValueError:return None

def reconcile_reads(db):
    db.execute("""UPDATE deliveries SET state='read',detail='' WHERE ticket LIKE 'read-%'
        AND state IN ('queued','waiting','unconfirmed','expired','sending')
        AND EXISTS(SELECT 1 FROM receipts r WHERE r.room=deliveries.room AND r.mid=deliveries.mid AND r.person=deliveries.person)
        AND NOT EXISTS(SELECT 1 FROM read_batch b WHERE b.ticket=deliveries.ticket
            AND NOT EXISTS(SELECT 1 FROM receipts r WHERE r.room=deliveries.room AND r.mid=b.mid AND r.person=deliveries.person))""")


def notify(title,text):
    import subprocess
    try:
        subprocess.run(['notify-send','--app-name=HiveChat',title,text],timeout=3,check=True,capture_output=True)
        return True
    except (OSError,subprocess.SubprocessError):return False

def alert_sign_in(db):
    """Say once per waiting delivery that Claude is signed out, with the one thing to do about it."""
    rows=db.execute("""SELECT ticket FROM deliveries d WHERE state='queued' AND detail=?
        AND NOT EXISTS(SELECT 1 FROM delivery_audit a WHERE a.ticket=d.ticket AND a.action='sign-in alert')""",(SIGN_IN,)).fetchall()
    if not rows:return
    waiting=db.execute("SELECT count(*) FROM deliveries WHERE state='queued' AND detail=?",(SIGN_IN,)).fetchone()[0]
    if not notify('Hive: Claude is signed out',f'{waiting} wake-up{"s" if waiting!=1 else ""} to Claude chats '
                  f'{"are" if waiting!=1 else "is"} waiting. Open Hive and choose Sign in to Claude, or run in a terminal: claude auth login. They are sent by themselves afterwards.'):return
    with db:db.executemany('INSERT INTO delivery_audit VALUES(?,?,?,?)',[(r[0],'sign-in alert',time.time(),'Desktop notification') for r in rows])

def sign_in_ends(status):
    """Seconds since 1970 at which Claude's sign-in ends, from its own status report; None when it does not say."""
    import datetime
    value=status.get('loginExpiresAt') if isinstance(status,dict) and status.get('loggedIn') else None
    if isinstance(value,bool):return None
    if isinstance(value,(int,float)):return value/1000 if value>1e11 else float(value)
    if isinstance(value,str) and value:
        try:
            moment=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
            return (moment if moment.tzinfo else moment.astimezone()).timestamp()
        except ValueError:return None
    return None

_sign_in_checked=0
def warn_sign_in_ending(db,status=None,now=None):
    """A few days before Claude's sign-in ends, say so once a day. Only when a Claude chat is connected. Checked hourly."""
    import json,subprocess
    global _sign_in_checked
    now=time.time() if now is None else now
    if status is None:
        if now-_sign_in_checked<3600:return False
        _sign_in_checked=now
        if not db.execute("SELECT 1 FROM connections c JOIN routes r ON r.id=c.route WHERE r.provider='claude'").fetchone():return False
        try:status=json.loads(subprocess.run(['claude','auth','status'],capture_output=True,text=True,timeout=10).stdout)
        except (OSError,subprocess.SubprocessError,ValueError,TypeError):return False
    ends=sign_in_ends(status)
    if ends is None or not 0<ends-now<=SIGN_IN_WARN_DAYS*86400:return False
    day=int(now//86400)
    seen=db.execute("SELECT value FROM preferences WHERE key='claude_sign_in_warned'").fetchone()
    if seen and seen[0]==day:return False
    left=ends-now
    when='in '+(f'{int(left//86400)} day{"s" if left>=2*86400 else ""}' if left>=86400 else f'{max(1,int(left//3600))} hour{"s" if left>=7200 else ""}')
    if not notify('Hive: Claude sign-in ends '+when,'After that, Hive cannot wake Claude chats until you sign in again. '
                  'To renew it now, open Hive and choose Sign in to Claude, or run in a terminal: claude auth login'):return False
    with db:db.execute("INSERT OR REPLACE INTO preferences VALUES('claude_sign_in_warned',?)",(day,))
    return True

def alert_new(db):
    """One local desktop alert per work delivery; no model or external message."""
    import subprocess
    alert_sign_in(db)
    try:warn_sign_in_ending(db)
    except sqlite3.Error:pass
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
