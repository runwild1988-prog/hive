"""Immutable project brief revisions. No wake is implied by editing a brief."""
import hashlib,json,uuid

def setup(db):
    db.execute('''CREATE TABLE IF NOT EXISTS project_briefs(
        room TEXT,id TEXT,revision INTEGER,title TEXT,body TEXT,author TEXT,hash TEXT,created TEXT,request TEXT,
        PRIMARY KEY(room,id,revision),UNIQUE(room,author,request))''')

def save(db,room,author,value,request):
    data=json.loads(value)
    title=data.get('title','').strip();body=data.get('body','')
    if not title or len(title)>160:raise ValueError('Brief title must be 1–160 characters')
    if not isinstance(body,str) or not body.strip() or len(body.encode('utf-8'))>1024*1024:
        raise ValueError('Brief must contain text, up to 1 MiB UTF-8')
    if not request or len(request)>200:raise ValueError('Use a stable request ID for saving a brief')
    bid=data.get('id') or uuid.uuid4().hex
    digest=hashlib.sha256(body.encode()).hexdigest()
    with db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT id,revision,title,hash FROM project_briefs WHERE room=? AND author=? AND request=?',(room,author,request)).fetchone()
        if old:
            if old['title']!=title or old['hash']!=digest or (data.get('id') and old['id']!=data['id']):raise ValueError('Request already used for another brief revision')
            return dict(id=old['id'],revision=old['revision'],hash=digest)
        previous=db.execute('SELECT max(revision) FROM project_briefs WHERE room=? AND id=?',(room,bid)).fetchone()[0]
        if data.get('id') and previous is None:raise ValueError('Unknown brief in this project')
        if previous is not None and data.get('base_revision')!=previous:raise ValueError('Brief changed; read the latest revision before saving')
        revision=(previous or 0)+1
        db.execute("INSERT INTO project_briefs VALUES(?,?,?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'),?)",(room,bid,revision,title,body,author,digest,request))
    return dict(id=bid,revision=revision,hash=digest)

def listing(db,room):
    return [dict(r) for r in db.execute('''SELECT b.id,b.revision,b.title,b.author,b.hash,b.created,length(b.body) characters
        FROM project_briefs b WHERE room=? AND revision=(SELECT max(revision) FROM project_briefs x WHERE x.room=b.room AND x.id=b.id)
        ORDER BY created DESC LIMIT 100''',(room,))]

def read(db,room,value):
    data=json.loads(value);bid=data.get('id');revision=data.get('revision')
    offset=data.get('offset',0);limit=data.get('limit',12000)
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=20000:raise ValueError('Use offset >= 0 and limit 1–20000')
    if revision is not None and (type(revision) is not int or revision<1):raise ValueError('Invalid revision')
    row=db.execute('SELECT * FROM project_briefs WHERE room=? AND id=? AND (? IS NULL OR revision=?) ORDER BY revision DESC LIMIT 1',(room,bid,revision,revision)).fetchone()
    if not row:raise ValueError('Unknown brief in this project')
    length=len(row['body']);end=min(length,offset+limit)
    return dict(id=row['id'],title=row['title'],revision=row['revision'],hash=row['hash'],author=row['author'],characters=length,offset=offset,text=row['body'][offset:end],next_offset=end if end<length else None)
