"""Short-lived owner-only reversal records; never replay external work."""
import json,secrets,time

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS owner_undo(token TEXT PRIMARY KEY,kind TEXT,payload TEXT,expires REAL)')

def save(db,kind,payload):
    setup(db)
    db.execute('DELETE FROM owner_undo WHERE expires<?',(time.time(),))
    token=secrets.token_urlsafe(24)
    db.execute('INSERT INTO owner_undo VALUES(?,?,?,?)',(token,kind,json.dumps(payload),time.time()+600))
    return token

def apply(db,token):
    setup(db)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT kind,payload,expires FROM owner_undo WHERE token=?',(token,)).fetchone()
        if not row or row[2]<time.time():raise ValueError('Undo expired or already used')
        data=json.loads(row[1]);changed=0
        if row[0]=='read':
            for room,mid,person in data:
                changed+=db.execute('DELETE FROM receipts WHERE room=? AND mid=? AND person=?',(room,mid,person)).rowcount
        elif row[0]=='dismiss':
            # The exact dismissed generation must still be current.
            ticket,room,stamp=data
            latest=db.execute('SELECT action,created FROM delivery_audit WHERE ticket=? ORDER BY rowid DESC LIMIT 1',(ticket,)).fetchone()
            if not latest or latest[0]!='dismiss' or latest[1]!=stamp:raise ValueError('Delivery changed; cannot undo this dismissal')
            changed=db.execute("UPDATE deliveries SET state='unconfirmed',detail='Dismissal undone; review before retry' WHERE ticket=? AND room=? AND state='dismissed'",(ticket,room)).rowcount
            if not changed:raise ValueError('Delivery changed; cannot undo this dismissal')
        else:raise ValueError('Unsupported undo record')
        db.execute('DELETE FROM owner_undo WHERE token=?',(token,))
    return dict(ok=True,restored=changed)
