"""Periodic metadata discovery for project roots, mounted shares and enrolled computers."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import hivedot
import inventory_agent as agent

def mounts():
    result={}
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        left,right=line.split(' - ',1)
        path=re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),left.split()[4])
        result[path]=right.split()[0]
    return result

def replace(db,source,records):
    with db:
        old=dict(db.execute('SELECT ref,stamp FROM docs WHERE source=?',(source,)))
        for ref,(project,body) in records.items():
            stamp=hashlib.sha256(body.encode()).hexdigest()
            if old.pop(ref,None)!=stamp:hivedot.save(db,project,source,ref,stamp,body)
        db.executemany('DELETE FROM docs WHERE source=? AND ref=?',((source,r) for r in old))
        db.execute('INSERT OR REPLACE INTO health VALUES(?,?,NULL)',(source,int(time.time())))

def unavailable(db,source,detail):
    with db:
        db.execute('INSERT INTO health VALUES(?,NULL,?) ON CONFLICT(source) DO UPDATE SET error=excluded.error',(source,detail))

GENERIC={'bin','include','src','lib','doc','docs','example','examples','package','export','tools','scripts','tests',
         'project','projects','workspace','training','work'}

DATED=re.compile(r'\d{4}-\d{2}\b')

def project_name(path):
    """Name a folder such as …/Game build/tools after the project that holds it.
    Dated run folders (…/experiments/2026-11-13-wallet-A/project) share the folder that collects them."""
    parts=Path(path).parts
    if parts[-1].casefold() not in GENERIC:
        return parts[-1]
    for part in reversed(parts[1:-1]):
        if part.casefold() not in GENERIC and not DATED.match(part):
            return part
    return parts[-1]

def project_records(found,host,aliases):
    records={}
    for path,names in found.items():
        project=aliases.get(path) or project_name(path)
        ref=host+' · '+path
        body=f'Project directory {project} on {host}: {path}'
        records[ref]=(project,body)
        for i in range(0,len(names),60):
            records[f'{ref} · files {1+i//60}']=(project,body+'\nProject files and tools: '+' · '.join(names[i:i+60]))
    return records

def scan(db,config):
    mount_map=mounts()
    netfs={'nfs','nfs4','cifs','smb3','fuse.sshfs','fuse.rclone','davfs','fuse.davfs'}
    home=Path.home()
    roots={str(Path(path).expanduser()):True for path in config['collections']}
    roots.update({str(Path(path).expanduser()):False for path in config['locations']})
    mounted={p for p,fs in mount_map.items() if fs in netfs}
    gvfs=Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))/'gvfs'
    if gvfs.is_dir():
        mounted.update(str(p) for p in gvfs.iterdir() if p.is_dir() and p.name.startswith(('smb-share:','sftp:','afp-volume:','dav:')))
    drives={p for p,fs in mount_map.items() if p.startswith(('/mnt/','/media/','/run/media/'))
            and fs in {'ext4','vfat','exfat','ntfs3','ntfs','fuseblk','xfs','btrfs','ext3','zfs'} and p not in roots}
    for path in drives:roots[path]=False
    for path in mounted:roots[path]=True
    aliases={str(home/'Work/common-room'):'Common Room'}
    ids={}
    for root in roots:
        try:
            info=os.stat(root);ids[root]=(info.st_dev,info.st_ino)
        except OSError:pass
    for path,container in roots.items():
        remote=path in mounted
        source=('Share · ' if remote else 'Drive · ' if path in drives else 'Projects · ')+path
        try:
            if not Path(path).is_dir() or (path in config['required_mounts'] and path not in mount_map):
                raise OSError('Location unavailable')
            before=os.stat(path)
            found=agent.projects(path,container,set(ids.values())-{ids.get(path)})
            records=project_records(found,'Network share' if remote else os.uname().nodename,aliases)
            if not os.path.samestat(before,os.stat(path)):raise OSError('Location changed during discovery')
            replace(db,source,records)
        except OSError as e:unavailable(db,source,str(e))
    for source, in db.execute("SELECT source FROM health WHERE source LIKE 'Share · %'").fetchall():
        if source.removeprefix('Share · ') not in mounted:unavailable(db,source,'Share disconnected; cached records retained')
    for source, in db.execute("SELECT source FROM health WHERE source LIKE 'Drive · %'").fetchall():
        if source.removeprefix('Drive · ') not in drives:unavailable(db,source,'Drive disconnected; cached records retained')
    for label,patterns in config['expected_shares'].items():
        present=any(any(pattern.casefold() in path.casefold() for pattern in patterns) for path in mounted)
        if present:replace(db,'NAS · '+label,{})
        else:unavailable(db,'NAS · '+label,'Awaiting authenticated share mount')
    hosts=dict(config['hosts'])
    sshconfig=home/'.ssh/config'
    if sshconfig.is_file():
        for line in sshconfig.read_text().splitlines():
            words=line.split()
            if words and words[0].lower()=='host':
                for alias in words[1:]:
                    if re.fullmatch(r'hive-[a-zA-Z0-9.-]+',alias):hosts.setdefault(alias,dict(target=alias))
    for label,entry in hosts.items():
        source='Host tools · '+label
        catalog='Host projects · '+label
        try:
            cmd=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=4','-o','ClearAllForwardings=yes']
            if entry.get('identity'):cmd+=['-o','IdentitiesOnly=yes','-i',str(Path(entry['identity']).expanduser())]
            proc=subprocess.run([*cmd,'--',entry['target'],'python3 -'],input=Path(agent.__file__).read_text(),
                                capture_output=True,text=True,timeout=35,check=True)
            result=json.loads(proc.stdout)
            replace(db,source,{f'{label} · {name}':(label,desc+'\nHost: '+label+' · '+name+' '+hivedot.software.CAPABILITIES.get(name,'')) for name,desc in result['software'].items()})
            replace(db,catalog,project_records(result['projects'],label,{}))
        except (OSError,ValueError,subprocess.SubprocessError,KeyError) as e:
            unavailable(db,source,'Remote inventory unavailable: '+type(e).__name__)
            unavailable(db,catalog,'Remote inventory unavailable: '+type(e).__name__)

if __name__=='__main__':
    os.umask(0o077)
    with closing(sqlite3.connect(hivedot.STATE/'hive.db',timeout=30)) as db:
        hivedot.prepare(db)
        # Looking around the PC and its network is opt-in: with no settings file there is nothing to look at.
        settings=hivedot.setting('HIVEDOT_DISCOVERY','discovery.json')
        if settings.is_file():
            scan(db,json.loads(settings.read_text()))
