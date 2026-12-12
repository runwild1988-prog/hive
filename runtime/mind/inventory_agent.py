"""Read local project/tool metadata. Also runs over an existing SSH connection via stdin."""
import json
import os
from pathlib import Path
import shutil
import subprocess

CONTAINERS={'projects','ai projects','work','workspace','workspaces','repos','src','x299-projects','tools'}
SKIP={'node_modules','target','build','dist','intermediate','binaries','saved','__pycache__','library','appdata','windows','system volume information','lost+found','vendor','venv','plugins-cache','plugins_backup','fabs','epic','steam','steamapps','models','cache','caches','dist-packages','appdata','program files','program files (x86)','windowsapps','ue_5.8','unrealengine','shaders','sandbox-vault','releases','thirdparty','third_party','megascans','__pypackages__','appcache','temp','tmp','downloads','gems','cachedata','site-packages','engine','vaultcache','deriveddatacache','trash','proc','sys','dev'}
MARKERS={'pyproject.toml','cargo.toml','package.json','go.mod','cmakelists.txt','makefile','setup.py','dockerfile','compose.yaml','.git'}
EXT={'.py','.sh','.ps1','.cpp','.h','.rs','.go','.ts','.js','.qml','.uproject','.uplugin','.csproj','.sln','.blend','.scad','.cs','.c','.hpp','.tsx','.jsx','.gd','.godot','.gguf','.safetensors','.onnx','.appimage'}
def visible(name):
    lower=name.lower()
    return not (name.startswith(('.','$','@','#')) or lower in SKIP or lower.startswith(('backup','windows-c-final','ue_5.','system32')) or any(x in lower for x in ('private','password','credential','secret','vault','recovery','browser-profile')))
def entries(folder,required=False):
    try:
        with os.scandir(folder) as stream:
            return [(e.name,e.is_dir(follow_symlinks=False)) for e in stream if not e.is_symlink()]
    except PermissionError:
        if required:raise
        return []
def projects(root,container=False,excluded=()):
    root=Path(root)
    found={}
    excluded=set(excluded)
    def catalog(folder):
        # Every file under a project is looked at each time this runs, so use what the folder listing already
        # says about an entry (link, folder or file) instead of asking the disk again for each one.
        paths=[]
        pending=[(str(folder),'')]
        while pending:
            directory,prefix=pending.pop()
            names=[];below=[];environment=False
            try:
                with os.scandir(directory) as stream:
                    for entry in stream:
                        name=entry.name
                        try:
                            if name=='pyvenv.cfg' and entry.is_file():environment=True
                            if entry.is_symlink():continue
                            folderlike=entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue
                        if folderlike:
                            if visible(name):below.append(name)
                        elif visible(name):
                            lower=name.lower()
                            if os.path.splitext(lower)[1] in EXT or lower in MARKERS or lower.startswith('readme'):names.append(prefix+name)
            except OSError:
                continue
            # A Python environment is somebody else's code, not this project's: nothing in it or below it is listed.
            if environment and prefix:continue
            paths.extend(names)
            pending.extend((os.path.join(directory,name),prefix+name+'/') for name in below)
        return sorted(paths)
    def discover(folder,depth,forced):
        info=folder.stat()
        if folder!=root and (info.st_dev,info.st_ino) in excluded:return
        if (folder/'pyvenv.cfg').is_file():return
        listing=entries(folder,required=folder==root)
        names={n.lower() for n,_ in listing}
        files=[n for n,d in listing if not d and visible(n)]
        if folder==root and container:
            loose=sorted(n for n in files if Path(n).suffix.lower() in EXT or n.lower() in MARKERS)
            if loose:found[str(folder)]=loose
        if folder!=root and (forced or names & MARKERS or any(Path(n).suffix.lower() in EXT for n in files)):
            found[str(folder)]=catalog(folder) if container else sorted(n for n in files if Path(n).suffix.lower() in EXT or n.lower().startswith('readme') or n.lower() in MARKERS)
        if depth<=0:return
        for n,d in listing:
            if d and visible(n):
                child=folder/n
                is_container=n.lower() in CONTAINERS
                if folder!=root and str(folder) in found and (not is_container or n.lower()=='src'):continue
                discover(child,depth-1,(folder==root and container) or folder.name.lower() in CONTAINERS)
    discover(root,3,False)
    return found

def software():
    result={}
    if shutil.which('dpkg-query'):
        cmd=['dpkg-query','-W','-f=${db:Status-Status}\t${binary:Package}\t${Version}\t${binary:Summary}\n']
        for line in subprocess.check_output(cmd,text=True,errors='replace').splitlines():
            fields=line.split('\t',3)
            if len(fields)==4 and fields[0]=='installed':
                result[fields[1]]=fields[2]+' · '+fields[3]
    elif shutil.which('pacman'):
        for line in subprocess.check_output(['pacman','-Q'],text=True).splitlines():
            name,version=line.split(' ',1); result[name]=version
    elif shutil.which('rpm'):
        for line in subprocess.check_output(['rpm','-qa','--qf','%{NAME}\t%{VERSION}\t%{SUMMARY}\n'],text=True).splitlines():
            name,version,summary=line.split('\t',2);result[name]=version+' · '+summary
    for folder in (Path.home()/'.local/bin',Path('/usr/local/bin')):
        if folder.is_dir():
            for p in folder.iterdir():
                if visible(p.name) and p.is_file() and os.access(p,os.X_OK):result['command '+p.name]=str(p)
    return result

if __name__=='__main__':
    home=Path.home()
    found=projects(home)
    for child in home.iterdir():
        if child.name.lower() in CONTAINERS and child.is_dir() and not child.is_symlink():
            found.update(projects(child,container=True))
    for root in ('/srv','/opt','/data'):
        if Path(root).is_dir():found.update(projects(root))
    print(json.dumps(dict(projects=found,software=software())))
