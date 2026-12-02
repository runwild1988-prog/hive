"""Read the Common Room delivery ledger without dispatching or changing jobs."""
from pathlib import Path
import sqlite3
import time

def issues(source):
    db=sqlite3.connect(Path(source['database']).expanduser().as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_intent'").fetchone():
            missing=db.execute("""SELECT i.mid,i.target FROM wake_intent i WHERE i.room=? AND NOT EXISTS
                (SELECT 1 FROM deliveries d WHERE d.room=i.room AND d.mid=i.mid AND d.person=i.person AND d.ticket LIKE 'wake-%')""",(source['room'],))
            for row in missing:
                yield source['project'],row['mid'],row['target'],'missing','Expected work wake has no delivery record'
        rows=db.execute("""SELECT d.mid,d.target,d.state,d.detail,d.started,d.ticket,
                   m.request,m.body,k.kind FROM deliveries d JOIN messages m ON m.room=d.room AND m.id=d.mid
                   LEFT JOIN post_kinds k ON k.room=m.room AND k.mid=m.id
                   WHERE d.room=? ORDER BY d.mid DESC,d.step""",(source['room'],))
        for row in rows:
            state=row['state']
            if state in ('failed','uncertain','unconfirmed'):
                reason=row['detail'] or 'Delivery requires review'
            elif state=='queued' and row['detail']:
                reason=row['detail']
            elif state in ('sending','waiting') and time.time()-row['started']>300:
                reason='Awaiting a receipt or reply for over five minutes'
            elif row['ticket'].startswith('read-') and row['kind']=='update' and row['body'].lstrip().casefold().startswith('@'+row['target'].split(' · ')[0].casefold()+' '):
                reason='Review addressed update: only a read notice was recorded'
            else:
                continue
            yield source['project'],row['mid'],row['target'],state,reason
    finally:
        db.close()

def refresh(db,source):
    """Keep an inspectable incident history as well as current source health."""
    alerts=list(issues(source))
    now=int(time.time())
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS handoff_alerts(room TEXT,mid INTEGER,target TEXT,reason TEXT,
                  state TEXT,first_seen INTEGER,last_seen INTEGER,resolved INTEGER,
                  PRIMARY KEY(room,mid,target,reason))""")
        active={(mid,target,reason) for _,mid,target,_,reason in alerts}
        for _,mid,target,state,reason in alerts:
            db.execute("""INSERT INTO handoff_alerts VALUES(?,?,?,?,?,?,?,NULL)
                ON CONFLICT(room,mid,target,reason) DO UPDATE SET state=excluded.state,
                last_seen=excluded.last_seen,resolved=NULL""",(source['room'],mid,target,reason,state,now,now))
        for key in db.execute('SELECT mid,target,reason FROM handoff_alerts WHERE room=? AND resolved IS NULL',(source['room'],)).fetchall():
            if tuple(key) not in active:
                db.execute('UPDATE handoff_alerts SET resolved=? WHERE room=? AND mid=? AND target=? AND reason=?',(now,source['room'],*key))
