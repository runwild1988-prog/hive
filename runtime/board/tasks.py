import identity
"""Quiet progress and exclusive task ownership within one group."""
import unicodedata
import health

def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS task_claims(
        room TEXT,task_key TEXT,title TEXT,owner TEXT,claim_id INTEGER,
        PRIMARY KEY(room,task_key),UNIQUE(room,claim_id))""")
    db.execute("CREATE TABLE IF NOT EXISTS post_kinds(room TEXT,mid INTEGER,kind TEXT,PRIMARY KEY(room,mid))")

def active(db,room):
    rows=[dict(r) for r in db.execute("""SELECT c.claim_id AS id,c.title,c.owner,m.name,
        msg.created AS created,coalesce(u.updated,CAST(strftime('%s',msg.created) AS INTEGER)) AS updated
        FROM task_claims c JOIN members m ON m.room=c.room AND m.id=c.owner
        LEFT JOIN messages msg ON msg.room=c.room AND msg.id=c.claim_id
        LEFT JOIN claim_renewals u ON u.room=c.room AND u.claim_id=c.claim_id
        WHERE c.room=? ORDER BY c.claim_id""",(room,))]
    import time
    threshold=health.settings(db,room)['claim_hours']*3600
    for row in rows:
        row['age_seconds']=max(0,int(time.time()-(row['updated'] or 0)))
        row['stale']=row['age_seconds']>threshold
    return rows

def modify(db,room,me,action,value,mid):
    if action=='claim':
        title=' '.join(value.split())
        if not 1<=len(title)<=160:raise ValueError("Use a task name of 1–160 characters")
        key=unicodedata.normalize('NFKC',title).casefold()
        row=db.execute("""SELECT c.claim_id,m.name FROM task_claims c JOIN members m
            ON m.room=c.room AND m.id=c.owner WHERE c.room=? AND c.task_key=?""",(room,key)).fetchone()
        if row:raise ValueError(f"Already claimed by {row['name']} (#{row['claim_id']})")
        db.execute("INSERT INTO task_claims VALUES(?,?,?,?,?)",(room,key,title,me,mid))
        return 'Claimed: '+title
    row=db.execute("SELECT title,owner FROM task_claims WHERE room=? AND claim_id=?",(room,int(value))).fetchone()
    if not row:raise ValueError("That claim is no longer active")
    if row['owner']!=me and me!=identity.owner_id(db):raise ValueError("Only the claim owner or board owner can close this claim")
    db.execute("DELETE FROM task_claims WHERE room=? AND claim_id=?",(room,int(value)))
    return ('Completed: ' if action=='finish' else 'Released: ')+row['title']
