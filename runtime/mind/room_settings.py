"""Edit room briefing preferences without losing concurrent changes."""
import fcntl
import json
import os
from pathlib import Path
import tempfile

def _load(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return []

def read(path):
    return [dict(room=s['room'],project=s['project'],enabled=s.get('wake_briefs',False),limit=s.get('brief_items',3))
            for s in _load(path) if 'room' in s]

def update(path,room,enabled,limit):
    if not 1<=limit<=8:raise ValueError('Choose 1–8 brief references')
    with (path.parent/'.settings.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        sources=_load(path)
        target=next((s for s in sources if s.get('room')==room),None)
        if target is None:raise ValueError('Unknown indexed room')
        target.update(wake_briefs=enabled,brief_items=limit)
        with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as out:
            name=Path(out.name)
            try:
                json.dump(sources,out,indent=2,ensure_ascii=False)
                out.write('\n');out.flush();os.fsync(out.fileno())
                os.replace(name,path)
            finally:
                name.unlink(missing_ok=True)
