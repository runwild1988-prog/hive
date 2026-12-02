"""Keep verified HiveDot snapshots on a second local disk. The NAS backup stays the off-machine copy."""
from contextlib import closing
import datetime
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import hivedot
import snapshots

KEEP=14

def run(folder,state=None,config=None,keep=KEEP):
    folder=Path(folder)
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive=folder/f'hive-{now}.zip'
    with closing(sqlite3.connect((Path(state or hivedot.STATE)/'hive.db').as_uri()+'?mode=ro',uri=True,timeout=30)) as db:
        snapshots.snapshot(db,config or hivedot.CONFIG,archive)
    # A snapshot counts only after it restores with matching checksums and a sound database.
    try:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            snapshots.restore(archive,Path(tmp)/'check')
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    for old in sorted(folder.glob('hive-*.zip'))[:-keep]:
        old.unlink()
    return archive

def main():
    os.umask(0o077)
    disk=Path(sys.argv[1]).resolve()
    if not disk.is_mount():
        raise SystemExit('Backup disk is not mounted')
    if disk.stat().st_dev==hivedot.STATE.stat().st_dev:
        raise SystemExit('Backup disk is the disk that holds the index')
    print(run(disk/'hivedot-backups'))

if __name__=='__main__':main()
