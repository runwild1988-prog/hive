#!/usr/bin/env python3
"""Daily verified copy of the chat board, its shared files and chat profiles on a second disk."""
from contextlib import closing
import datetime
import os
from pathlib import Path
import sqlite3
import sys
import tarfile

KEEP = 14
STATE = Path(os.environ.get("COMMON_ROOM_STATE", Path.home()/".local/state/common-room"))


def run(folder, state=STATE, keep=KEEP):
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    partial = folder/f'.board-{now}.partial'
    try:
        # SQLite's own backup gives a consistent copy while the dispatcher keeps writing.
        with closing(sqlite3.connect((state/'room.db').as_uri()+'?mode=ro', uri=True, timeout=30)) as source, \
             closing(sqlite3.connect(partial)) as copy:
            source.backup(copy)
            expected = source.execute('SELECT count(*) FROM messages').fetchone()[0]
            # Make the copy one self-contained file, then check it before it counts as a backup.
            copy.execute('PRAGMA journal_mode=DELETE')
            if copy.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise ValueError('Board copy failed its integrity check')
            if copy.execute('SELECT count(*) FROM messages').fetchone()[0] < expected:
                raise ValueError('Board copy is missing messages')
        board = folder/f'board-{now}.db'
        partial.rename(board)
    finally:
        partial.unlink(missing_ok=True)
    # Shared files and the chats' connection profiles are needed to restore a working board.
    files = folder/f'files-{now}.tar.gz'
    with tarfile.open(files, 'w:gz') as archive:
        if (state/'attachments').is_dir():
            archive.add(state/'attachments', 'attachments')
        for profile in sorted(state.glob('*.json')):
            archive.add(profile, profile.name)
    for pattern in ('board-*.db', 'files-*.tar.gz'):
        for old in sorted(folder.glob(pattern))[:-keep]:
            old.unlink()
    return board


def main():
    os.umask(0o077)
    disk = Path(sys.argv[1]).resolve()
    if not disk.is_mount():
        raise SystemExit('Backup disk is not mounted')
    if disk.stat().st_dev == STATE.stat().st_dev:
        raise SystemExit('Backup disk is the disk that holds the board')
    print(run(disk/'hive-backups'))


if __name__ == '__main__':
    main()
