"""Portable, bounded workers. Only owner-configured roots and project allowlists."""
import collections,hashlib,json,os,sqlite3,time
from pathlib import Path
from contextlib import closing
import worker_settings

def inventory(config):
    root=Path(config.get('root','')).expanduser()
    if not root.is_absolute() or not root.is_dir():raise ValueError('Configure an absolute existing root for this worker')
    root=root.resolve()
    limit=config.get('max_files',5000)
    if type(limit) is not int or not 1<=limit<=100000:raise ValueError('max_files must be 1–100000')
    counts=collections.Counter();total=0;errors=0;truncated=False;started=time.monotonic()
    def failed(_):
        nonlocal errors
        errors+=1
    for folder,dirs,files in os.walk(root,followlinks=False,onerror=failed):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d not in ('node_modules','venv','__pycache__') and not (Path(folder)/d).is_symlink())
        for name in sorted(files):
            if name.startswith('.') or (Path(folder)/name).is_symlink():continue
            if total>=limit or time.monotonic()-started>10:truncated=True;break
            counts[Path(name).suffix.lower() or '(no extension)']+=1;total+=1
        if truncated:break
        if time.monotonic()-started>10:truncated=True;break
    return dict(files=total,extensions=dict(counts.most_common(50)),truncated=truncated,unreadable_directories=errors,
                excluded='hidden entries, symlinks, node_modules, venv, __pycache__',evidence='File names only; file contents were not read')

def run(state,room,name,request,media=None):
    if media:raise ValueError('This worker uses its configured root; no extra input is accepted')
    config=worker_settings.load(name)
    if not config.get('enabled',False) or room not in config.get('rooms',[]):raise ValueError('Worker is not enabled for this project')
    if config.get('kind')!='file-inventory':raise ValueError('This package supports file-inventory workers; install a supported adapter for this job')
    if not isinstance(request,str) or not 1<=len(request)<=200:raise ValueError('Provide a stable worker request ID')
    # Config changes do not silently reuse an old result for a different action.
    fingerprint=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    with closing(sqlite3.connect(Path(state)/'hive.db',timeout=15)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS worker_results(room TEXT,worker TEXT,request TEXT,report TEXT,PRIMARY KEY(room,worker,request))')
        db.execute('CREATE TABLE IF NOT EXISTS portable_jobs(room TEXT,worker TEXT,request TEXT,config_hash TEXT,state TEXT,PRIMARY KEY(room,worker,request))')
        with db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT config_hash,state FROM portable_jobs WHERE room=? AND worker=? AND request=?',(room,name,request)).fetchone()
            if old:
                if old[0]!=fingerprint:raise ValueError('Request ID belongs to a different worker configuration')
                report=db.execute('SELECT report FROM worker_results WHERE room=? AND worker=? AND request=?',(room,name,request)).fetchone()
                if report:return json.loads(report[0])
                raise ValueError('This request is already running or needs review; it will not be repeated')
            db.execute("INSERT INTO portable_jobs VALUES(?,?,?,?,'running')",(room,name,request,fingerprint))
        try:result=inventory(config)
        except (ValueError,OSError) as exc:result={'error':str(exc)}
        report=dict(worker=name,request=request,checked_at=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),**result)
        with db:
            db.execute('INSERT INTO worker_results VALUES(?,?,?,?)',(room,name,request,json.dumps(report)))
            db.execute("UPDATE portable_jobs SET state='finished' WHERE room=? AND worker=? AND request=?",(room,name,request))
        return report
