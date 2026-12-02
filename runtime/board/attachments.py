"""Room attachment storage and bounded previews for automatic participants."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

LIMIT = 64 * 1024 * 1024

def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS attachments
        (room TEXT,mid INTEGER,slot INTEGER,path TEXT,name TEXT,size INTEGER,
         PRIMARY KEY(room,mid,slot))""")

def source(value):
    if value.startswith("file:"):
        uri = urlsplit(value)
        if uri.netloc not in ("", "localhost"):
            raise ValueError("Drop a local file")
        value = unquote(uri.path)
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Choose a local file")
    return path

def store(db,state,room,mid,paths):
    if not paths:
        return
    if len(paths)>8:
        raise ValueError("Choose up to eight files per message")
    parent = state/"attachments"/hashlib.sha256(room.encode()).hexdigest()
    parent.mkdir(parents=True,exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=parent))
    total = 0
    try:
        for i, path in enumerate(paths):
            if not path.is_file():
                raise ValueError(f"Cannot attach {path.name}: choose a regular file")
            target = folder/str(i)/path.name
            target.parent.mkdir()
            with path.open("rb") as src, target.open("xb") as dst:
                while chunk := src.read(1024*1024):
                    total += len(chunk)
                    if total > LIMIT:
                        raise ValueError("Attachments must total 64 MiB or less per message")
                    dst.write(chunk)
            target.chmod(0o400)
            db.execute("INSERT INTO attachments VALUES(?,?,?,?,?,?)",
                       (room,mid,i,str(target),path.name,target.stat().st_size))
    except BaseException:
        shutil.rmtree(folder)
        raise
    return folder

def items(db,room,mid):
    return [dict(path=p,url=Path(p).as_uri(),name=n,size=s,
                 image=Path(n).suffix.lower() in (".png",".jpg",".jpeg",".webp",".gif",".bmp"))
            for p,n,s in db.execute("SELECT path,name,size FROM attachments WHERE room=? AND mid=? ORDER BY slot",(room,mid))]

def context(items):
    descriptions=[]
    images=[]
    for item in items:
        path=Path(item['path'])
        entry=dict(name=item['name'],bytes=item['size'])
        if item['image']:
            images.append(path)
        else:
            with path.open('rb') as f:
                data=f.read(4096)
            try:
                if b'\x00' not in data:
                    entry['excerpt']=data.decode('utf-8') if len(data)<4096 else data.decode('utf-8',errors='ignore')
            except UnicodeDecodeError:
                pass
        descriptions.append(entry)
    return descriptions,images
