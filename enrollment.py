"""Enroll newly created groups using HiveDot's existing settings lock and format."""
import fcntl,json,os,tempfile
from pathlib import Path

def enroll(config,database,room,name):
    return change(config,lambda sources:None if any(s.get('room')==room and Path(s.get('database','')).expanduser().resolve()==database.resolve() for s in sources)
                  else dict(name='Hive group '+room,project=name,database=str(database),room=room,wake_briefs=True,brief_items=3))

def enroll_folder(config,folder,room,name):
    """Index the notes kept in a project's folder (top-level Markdown and text files)."""
    folder=Path(folder).expanduser().resolve()
    return change(config,lambda sources:None if any(Path(s.get('folder','/nonexistent')).expanduser().resolve()==folder for s in sources if 'folder' in s)
                  else dict(name='Hive project folder '+room,project=name,folder=str(folder),extensions=['.md','.txt']))

def change(config,entry):
    config.parent.mkdir(parents=True,exist_ok=True)
    with (config.parent/'.settings.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        # A new install has no settings file until its first project.
        sources=json.loads(config.read_text()) if config.exists() else []
        added=entry(sources)
        if added is None:
            return False
        sources.append(added)
        temp=None
        try:
            with tempfile.NamedTemporaryFile('w',dir=config.parent,delete=False) as out:
                temp=Path(out.name);json.dump(sources,out,indent=2,ensure_ascii=False);out.write('\n');out.flush();os.fsync(out.fileno())
            temp.replace(config)
        finally:
            if temp:temp.unlink(missing_ok=True)
    return True
