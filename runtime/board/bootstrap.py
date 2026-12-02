"""Create a private, empty board without replacing any existing installation."""
import os
import sqlite3
import tempfile
from pathlib import Path

def create(state, owner_name):
    if not isinstance(owner_name,str) or not owner_name.strip() or len(owner_name.strip())>80:
        raise ValueError('Enter an owner name of 1–80 characters')
    if any(ord(c)<32 for c in owner_name):
        raise ValueError('Owner name must not contain control characters')
    state=Path(state).expanduser().resolve()
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    destination=state/'room.db'
    if destination.exists():raise ValueError('Board already exists; setup never replaces it')
    import room,groups,attachments,existing,tasks,awareness,health
    fd,name=tempfile.mkstemp(prefix='.bootstrap-',suffix='.db',dir=state)
    os.close(fd)
    try:
        db=sqlite3.connect(name)
        try:
            db.executescript(room.SCHEMA)
            groups.setup(db);attachments.setup(db);existing.setup(db)
            tasks.setup(db);awareness.setup(db);health.setup(db)
            db.execute('CREATE TABLE board_identity(singleton INTEGER PRIMARY KEY CHECK(singleton=1),person TEXT NOT NULL,name TEXT NOT NULL)')
            db.execute("INSERT INTO board_identity VALUES(1,'owner',?)",(owner_name.strip(),))
            db.commit()
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise RuntimeError('New board integrity check failed')
        finally:db.close()
        # Atomic publish with no-clobber behavior, including concurrent setup.
        os.link(name,destination)
    finally:
        Path(name).unlink(missing_ok=True)
    return dict(ok=True,state=str(state),owner='owner',name=owner_name.strip())
