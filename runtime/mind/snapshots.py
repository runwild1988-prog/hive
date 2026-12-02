"""Portable, checksummed snapshots. Restore into a new directory."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

def snapshot(db,config,destination):
    dest=Path(destination).expanduser().absolute()
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root=Path(tmp)
        with closing(sqlite3.connect(root/'hive.db')) as copy:
            db.backup(copy)
        shutil.copyfile(config,root/'sources.json')
        members=['hive.db','sources.json']
        discovery=Path(config).with_name('discovery.json')
        if discovery.is_file():
            shutil.copyfile(discovery,root/'discovery.json')
            members.append('discovery.json')
        hashes={}
        for n in members:
            with (root/n).open('rb') as f:
                hashes[n]=hashlib.file_digest(f,'sha256').hexdigest()
        with zipfile.ZipFile(root/'backup','w',zipfile.ZIP_DEFLATED) as z:
            for n in members:z.write(root/n,n)
            z.writestr('manifest.json',json.dumps(hashes))
        os.link(root/'backup',dest)
    return dest

def restore(archive,destination):
    dest=Path(destination).expanduser().absolute()
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():raise FileExistsError(f'Restore requires a new directory: {dest}')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        output=Path(tmp)/'restored'
        output.mkdir()
        with zipfile.ZipFile(archive) as z:
            expected=json.loads(z.read('manifest.json'))
            for n in ['sources.json','hive.db']+(['discovery.json'] if 'discovery.json' in expected else []):
                with z.open(n) as src,(output/n).open('xb') as target:
                    shutil.copyfileobj(src,target)
                with (output/n).open('rb') as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=expected[n]:
                        raise ValueError(f'Checksum mismatch: {n}')
        with closing(sqlite3.connect((output/'hive.db').as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
                raise ValueError('Restored database failed integrity check')
        output.rename(dest)
    return dest
