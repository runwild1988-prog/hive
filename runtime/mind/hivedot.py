#!/usr/bin/env python3
"""Local HiveDot pilot. All writes go to HiveDot's private state directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import software
import stat
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
# Shipped inside Hive (…/runtime/mind) the code folder is read-only and shared, so each person's settings and
# index live in their own folders. Run from a working copy, everything stays where it always was.
SHIPPED = ROOT.parent.name=="runtime"
_config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")/"hive"
_state = Path(os.environ.get("XDG_STATE_HOME") or Path.home()/".local/state")/"hive"

def setting(variable,name):
    """Where one settings file is: named in the environment, else the person's own folder when shipped, else beside the code."""
    return Path(os.environ.get(variable) or (_config if SHIPPED else ROOT)/name)

STATE = Path(os.environ.get("HIVEDOT_STATE") or (_state/"knowledge" if SHIPPED else Path.home()/".local/state/hivedot"))
CONFIG = setting("HIVEDOT_CONFIG","sources.json")

def sources(path=None):
    """What this install was asked to index. A new install has no settings file yet: nothing to index, not an error."""
    try:
        return json.loads((path or CONFIG).read_text())
    except FileNotFoundError:
        return []
TOKEN = re.compile(r"\b(?:crsr_|sk-|ghp_|github_pat_)[\w-]+|(?i:Bearer)\s+[\w.~-]{8,}")
PRIVATE_KEY = re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?(?:-----END [^-\n]*PRIVATE KEY-----|\Z)",re.S)
SECRET = re.compile(r"""(?ix)\b(?:password|api[_-]?key|secret|access[_-]?token)\b["']?\s*[:=]\s*(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)""")
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, project TEXT, source TEXT, ref TEXT, stamp TEXT, body TEXT, UNIQUE(source,ref));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(ref,body,content='docs',content_rowid='id',tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS add_doc AFTER INSERT ON docs BEGIN
 INSERT INTO search(rowid,ref,body) VALUES(new.id,new.ref,new.body); END;
CREATE TRIGGER IF NOT EXISTS remove_doc AFTER DELETE ON docs BEGIN
 INSERT INTO search(search,rowid,ref,body) VALUES('delete',old.id,old.ref,old.body); END;
CREATE TRIGGER IF NOT EXISTS change_doc AFTER UPDATE ON docs BEGIN
 INSERT INTO search(search,rowid,ref,body) VALUES('delete',old.id,old.ref,old.body);
 INSERT INTO search(rowid,ref,body) VALUES(new.id,new.ref,new.body); END;
CREATE TABLE IF NOT EXISTS evidence_links(source TEXT,ref TEXT,relation TEXT,target TEXT,PRIMARY KEY(source,ref,relation));
CREATE TABLE IF NOT EXISTS note_revisions(old_ref TEXT PRIMARY KEY,new_ref TEXT UNIQUE,evidence TEXT);
CREATE TABLE IF NOT EXISTS health(source TEXT PRIMARY KEY,last_ok INTEGER,error TEXT);
"""

def prepare(db):
    """Create the schema. Rebuild a search table from before word-form matching was added."""
    db.executescript(SCHEMA)
    made=db.execute("SELECT sql FROM sqlite_master WHERE name='search'").fetchone()[0]
    if 'porter' in made:
        return
    try:
        db.executescript("""BEGIN IMMEDIATE;
            DROP TRIGGER IF EXISTS add_doc;DROP TRIGGER IF EXISTS remove_doc;DROP TRIGGER IF EXISTS change_doc;
            DROP TABLE IF EXISTS search;"""+SCHEMA+"INSERT INTO search(search) VALUES('rebuild');COMMIT;")
    except sqlite3.Error:
        db.rollback()
        raise

FILLER={'a','an','and','are','do','for','how','i','in','is','my','of','on','or','the','to','we','what','which','with'}
FIND="""SELECT docs.id,project,docs.ref,CASE WHEN health.error IS NOT NULL THEN 'Cached: source unavailable' END,snippet(search,1,'[',']','…',26)
    FROM search JOIN docs ON docs.id=search.rowid LEFT JOIN health ON health.source=docs.source
    WHERE search MATCH ? AND NOT EXISTS (SELECT 1 FROM note_revisions WHERE old_ref=docs.ref) AND (?='' OR project=?)
    ORDER BY (project=?) DESC,bm25(search,4,1),docs.id DESC LIMIT ?"""

def find(db,text,project='',limit=8,only=''):
    """Results containing every word, then results containing only some of them.
    `project` is listed first; `only` restricts the search to one project."""
    words=list(dict.fromkeys(re.findall(r'\w+',text.casefold())))[:20]
    words=[w for w in words if w not in FILLER] or words
    if not words:
        return [],[]
    quoted=['"'+w+'"' for w in words]
    exact=db.execute(FIND,(' AND '.join(quoted),only,only,project,limit)).fetchall()
    partial=[]
    if len(exact)<limit and len(words)>1:
        have={row[0] for row in exact}
        partial=[row for row in db.execute(FIND,(' OR '.join(quoted),only,only,project,limit+len(have))) if row[0] not in have][:limit-len(exact)]
    return [row[1:] for row in exact],[row[1:] for row in partial]

def save(db, project, source, ref, stamp, body):
    clean = SECRET.sub('[redacted]', TOKEN.sub('[redacted]',PRIVATE_KEY.sub('[redacted]',body)))
    db.execute("""INSERT INTO docs(project,source,ref,stamp,body) VALUES(?,?,?,?,?)
        ON CONFLICT(source,ref) DO UPDATE SET project=excluded.project,stamp=excluded.stamp,body=excluded.body""",
        (project,source,ref,stamp,clean))

def add_note(db,project,author,text,evidence,previous=None):
    ref='note/'+uuid.uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        if previous:
            old=db.execute("SELECT body FROM docs WHERE ref=? AND project=? AND source='notes'",(previous,project)).fetchone()
            if not old or not old[0].startswith(author+': '):
                raise ValueError('Choose your own current note from this project')
            db.execute('INSERT INTO note_revisions VALUES(?,?,?)',(previous,ref,evidence))
        save(db,project,'notes',ref,str(time.time_ns()),author+': '+text+('\nEvidence: '+evidence if evidence else ''))
    return ref

SKIP_DIRS = {'node_modules','__pycache__','Intermediate','Saved','Binaries','build','dist','venv'}
PRIVATE = re.compile(r'credential|secret|password|private.key|\.pem$|\.key$',re.I)

def source_identity(folder,source):
    if 'mount' in source and not Path(source['mount']).expanduser().is_mount():
        raise OSError('Configured volume is offline')
    stat=folder.stat()
    return stat.st_dev,stat.st_ino

def files(db,s):
    folder=Path(s['folder']).expanduser()
    identity=source_identity(folder,s)
    seen=set()
    processed=0
    def fail(exc):
        raise exc
    for directory, dirs, names in os.walk(folder,onerror=fail):
        dirs[:]=[name for name in dirs if s.get('recursive') and not name.startswith('.') and
                 name not in SKIP_DIRS and not PRIVATE.search(name) and not (Path(directory)/name).is_symlink()]
        for name in names:
            path=Path(directory)/name
            if name.startswith('.') or PRIVATE.search(name) or path.suffix not in s['extensions'] or path.is_symlink():
                continue
            info=path.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size>512*1024:
                continue
            ref=str(path)
            stamp=f'v2-{info.st_ctime_ns}-{info.st_mtime_ns}-{info.st_size}'
            seen.add(ref)
            if db.execute('SELECT 1 FROM docs WHERE source=? AND ref=? AND stamp=?',(s['name'],ref,stamp)).fetchone():
                continue
            with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
                opened=os.fstat(stream.fileno())
                if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info,opened):
                    raise OSError('File changed during scan')
                content=stream.read(512*1024+1)
            if len(content)>512*1024:
                raise OSError('File grew during scan')
            save(db,s['project'],s['name'],ref,stamp,content.decode(errors='replace'))
            processed+=1
            if processed%100==0:
                db.commit()
    if source_identity(folder,s)!=identity:
        raise OSError('Source changed during scan')
    with db:
        db.execute('DELETE FROM evidence_links WHERE source=?',(s['name'],))
        for file,links in s.get('evidence_links',{}).items():
            ref=str(folder/file)
            if ref in seen:
                db.executemany('INSERT INTO evidence_links VALUES(?,?,?,?)',
                               [(s['name'],ref,relation,os.path.expanduser(target)) for relation,target in links.items()])
        for ref, in db.execute('SELECT ref FROM docs WHERE source=?',(s['name'],)).fetchall():
            if ref not in seen:
                db.execute('DELETE FROM docs WHERE source=? AND ref=?',(s['name'],ref))

class GroupDeleted(ValueError):
    """The chat group behind a board source no longer exists. Its indexed records are kept."""

def board(db,s):
    path=Path(s['database']).expanduser()
    reader=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        if not reader.execute('SELECT 1 FROM rooms WHERE id=?',(s['room'],)).fetchone():
            raise GroupDeleted('Group deleted; its indexed records are kept')
        # Reconcile a consistent public snapshot, including restores reusing message IDs.
        rows=reader.execute("""SELECT m.id,p.name,m.body FROM messages m JOIN members p
            ON p.room=m.room AND p.id=m.sender WHERE m.room=? AND m.recipient IS NULL""",(s['room'],))
        with db:
            seen=set()
            for mid,name,body in rows:
                ref=f"{s['project']} #{mid}"
                seen.add(ref)
                text=name+' — '+body
                stamp='v2-'+hashlib.sha256(text.encode()).hexdigest()
                if not db.execute('SELECT 1 FROM docs WHERE source=? AND ref=? AND stamp=?',(s['name'],ref,stamp)).fetchone():
                    save(db,s['project'],s['name'],ref,stamp,text)
            for ref, in db.execute('SELECT ref FROM docs WHERE source=?',(s['name'],)).fetchall():
                if ref not in seen:
                    db.execute('DELETE FROM docs WHERE source=? AND ref=?',(s['name'],ref))
    finally:
        reader.close()

def sync(db):
    errors=0
    for s in sources():
        try:
            if s.get('inventory'):
                software.sync(db,s,save)
            else:
                (files if 'folder' in s else board)(db,s)
            if s.get('wake_briefs'):
                import handoffs
                handoffs.refresh(db,s)
            with db:
                db.execute('INSERT OR REPLACE INTO health VALUES(?,?,NULL)',(s['name'],int(time.time())))
        except (ValueError,OSError,sqlite3.Error) as exc:
            db.rollback()
            # A deleted group is a settled state, not a failed refresh.
            errors+=not isinstance(exc,GroupDeleted)
            with db:
                db.execute('INSERT INTO health VALUES(?,NULL,?) ON CONFLICT(source) DO UPDATE SET error=excluded.error',(s['name'],str(exc)))
            print(s['name'],exc,file=sys.stderr)
    return int(bool(errors))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for cmd in ('sync','status','handoffs','workers'):
        commands.add_parser(cmd)
    links=commands.add_parser('links',help='Follow a capability reference to its evidence')
    links.add_argument('ref')
    prefs=commands.add_parser('room-settings')
    prefs.add_argument('--room')
    prefs.add_argument('--briefs',choices=('on','off'))
    prefs.add_argument('--limit',type=int,choices=range(1,9))
    backup=commands.add_parser('backup')
    backup.add_argument('archive')
    restore=commands.add_parser('restore')
    restore.add_argument('archive')
    restore.add_argument('destination')
    inventory=commands.add_parser('software',help='Browse local software or search by capability')
    inventory.add_argument('query',nargs='?',default='')
    search=commands.add_parser('search')
    search.add_argument('query')
    search.add_argument('--project',default='')
    note=commands.add_parser('note')
    note.add_argument('--supersedes')
    history=commands.add_parser('note-history')
    history.add_argument('ref')
    for field in ('project','author','evidence','text'):
        note.add_argument('--'+field,required=True)
    args=parser.parse_args()
    os.umask(0o077)
    if args.command=='room-settings':
        import room_settings
        if args.room or args.briefs or args.limit:
            if not (args.room and args.briefs and args.limit):
                parser.error('Supply --room, --briefs and --limit together')
            room_settings.update(CONFIG,args.room,args.briefs=='on',args.limit)
        print(json.dumps(room_settings.read(CONFIG),ensure_ascii=False))
        return 0
    if args.command=='restore':
        import snapshots
        print(snapshots.restore(args.archive,args.destination))
        return 0
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with sqlite3.connect(STATE/'hive.db',timeout=30) as db:
        db.execute('PRAGMA journal_mode=WAL')
        prepare(db)
        if args.command=='backup':
            import snapshots
            print(snapshots.snapshot(db,CONFIG,args.archive))
            return 0
        if args.command=='sync':
            return sync(db)
        if args.command=='handoffs':
            from handoffs import issues
            for source in sources():
                if source.get('wake_briefs'):
                    for issue in issues(source):
                        print(' | '.join(map(str,issue)))
            return 0
        if args.command=='workers':
            try:
                latest=db.execute('''SELECT worker,report FROM worker_results WHERE rowid IN
                    (SELECT max(rowid) FROM worker_results GROUP BY worker) ORDER BY worker''').fetchall()
            except sqlite3.OperationalError:
                latest=[]
            for worker,text in latest:
                report=json.loads(text)
                if report.get('error'):summary='could not run: '+report['error']
                elif 'problems' in report:summary='; '.join(report['problems']) or 'no problems'
                elif 'heartbeat' in report:summary='heartbeat '+report['heartbeat']
                else:summary='completed'
                print(worker,report.get('checked_at'),summary,sep=' | ')
            try:
                alerts=db.execute("SELECT problem,datetime(first_seen,'unixepoch','localtime') FROM worker_alerts WHERE resolved IS NULL ORDER BY first_seen").fetchall()
            except sqlite3.OperationalError:
                alerts=[]
            for problem,since in alerts:
                print('Open alert',problem,'since '+since,sep=' | ')
            if not alerts:print('No open alerts')
            return 0
        if args.command=='links':
            rows=db.execute('''SELECT relation,target,CASE WHEN EXISTS(SELECT 1 FROM docs WHERE docs.ref=e.target) THEN 'indexed' ELSE 'reference' END
                FROM evidence_links e WHERE ref=? ORDER BY relation''',(os.path.expanduser(args.ref),))
        elif args.command=='status':
            rows=db.execute("""SELECT h.source,count(d.id),datetime(h.last_ok,'unixepoch','localtime'),h.error
                FROM health h LEFT JOIN docs d ON d.source=h.source GROUP BY h.source""")
        elif args.command=='software':
            query=software.query_terms(args.query)
            if query:
                found=software.matches(db,args.query)
                for item in found:
                    print(item['tool'],item['details'],sep=' | ')
                    if item['cached']: print('Cached: inventory source unavailable')
                if not found:print('No matching record in the scanned software sources.')
                return 0
            elif args.query.strip():
                parser.error('Enter a tool name or a capability')
            else:
                rows=db.execute("SELECT ref FROM docs WHERE source=? OR source LIKE 'Host tools · %' ORDER BY ref",(software.SOURCE,))
        elif args.command=='note-history':
            rows=db.execute('''WITH RECURSIVE chain(ref) AS (VALUES(?) UNION SELECT old_ref FROM note_revisions JOIN chain ON new_ref=ref
                UNION SELECT new_ref FROM note_revisions JOIN chain ON old_ref=ref)
                SELECT docs.ref,project,body FROM docs JOIN chain USING(ref) WHERE source='notes' ORDER BY docs.id''',(args.ref,))
        elif args.command=='search':
            if not re.search(r'\w',args.query):
                parser.error('Enter a search term')
            rows,partial=find(db,args.query,args.project)
            if partial:
                rows=[*rows,('Partial matches (not every word found):',),*partial]
        else:
            print(add_note(db,args.project,args.author,args.text,args.evidence,args.supersedes))
            return 0
        for row in rows:
            print(' | '.join(str(v) for v in row if v is not None))
    return 0

if __name__=='__main__':
    sys.exit(main())
