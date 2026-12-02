"""Read-only deliveries share the normal authenticated room transports."""
import health
import time
import uuid
import audience
import directory
import tasks

def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS read_jobs(room TEXT,mid INTEGER,person TEXT,PRIMARY KEY(room,mid,person))")

def is_read(db,room,mid,person):
    return db.execute("SELECT 1 FROM read_jobs WHERE room=? AND mid=? AND person=?",(room,mid,person)).fetchone() is not None

def enqueue(db,room,mid,sender,body):
    config=db.execute("SELECT enabled FROM groupsettings WHERE room=?",(room,)).fetchone()
    if config and not config[0]:return
    import groups
    members=groups.participants(db,room)
    scheduled={r[0] for r in db.execute('SELECT person FROM deliveries WHERE room=? AND mid=? UNION SELECT person FROM turns WHERE room=? AND root=?',(room,mid,room,mid))}
    readers=audience.recipients(body,members,sender)
    for m in readers:
        person=m['person']
        if person in scheduled:continue
        native='route' in m
        table='deliveries' if native else 'turns'
        step=db.execute(f'SELECT coalesce(max(step),0)+1 FROM {table} WHERE room=? AND root=?',(room,mid)).fetchone()[0]
        db.execute("INSERT INTO read_jobs VALUES(?,?,?)",(room,mid,person))
        delay=health.settings(db,room)['read_delay']
        # Zero means fold awareness into the next work wake, with no extra model turn.
        if delay==0:continue
        if native:
            batch=db.execute("""SELECT d.ticket FROM deliveries d WHERE d.room=? AND d.person=?
                AND d.ticket LIKE 'read-%' AND d.state='queued' AND d.started>?
                AND EXISTS(SELECT 1 FROM read_batch present WHERE present.ticket=d.ticket)
                AND (SELECT count(*) FROM read_batch b WHERE b.ticket=d.ticket)<10
                ORDER BY d.rowid LIMIT 1""",(room,person,time.time())).fetchone()
            if batch:
                db.execute('INSERT INTO read_batch VALUES(?,?)',(batch[0],mid))
                continue
            ticket='read-'+uuid.uuid4().hex
            db.execute("""INSERT INTO deliveries(ticket,room,root,mid,target,person,route,step,state,started)
                          VALUES(?,?,?,?,?,?,?,?,'queued',?)""",(ticket,room,mid,mid,m['label'],person,m['route'],step,time.time()+delay))
            db.execute('INSERT INTO read_batch VALUES(?,?)',(ticket,mid))
        else:
            continue

def context(db,room):
    return dict(claims=tasks.active(db,room),
                awaiting_replies=[dict(r) for r in db.execute("""SELECT target,mid FROM deliveries WHERE room=?
                    AND state IN ('sending','waiting') AND ticket NOT LIKE 'read-%' ORDER BY rowid DESC LIMIT 10""",(room,))],
                recent_progress=[dict(r) for r in db.execute("""SELECT m.id,p.name,m.body FROM post_kinds k
                    JOIN messages m ON m.room=k.room AND m.id=k.mid JOIN members p ON p.room=m.room AND p.id=m.sender
                    WHERE k.room=? AND k.kind='update' AND m.recipient IS NULL ORDER BY m.id DESC LIMIT 3""",(room,))])
