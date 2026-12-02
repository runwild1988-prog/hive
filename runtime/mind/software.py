"""Read local installation records and executable paths without launching discovered apps."""
import configparser
import os
from pathlib import Path
import re
from glob import glob
from importlib import metadata
import socket

SOURCE = 'Installed software'
CAPABILITIES = {
    'blender': 'Create and edit 3D meshes, mesh modeling, sculpting, rendering, animation and export.',
    'meshlab': 'Inspect, repair and simplify 3D meshes.',
    'openscad': 'Create parametric solid geometry and export a 3D mesh.',
    'freecad': 'Design parametric CAD parts and export meshes.',
    'ffmpeg': 'Convert video and audio, encode clips, extract frames.',
    'imagemagick': 'Resize images and convert image formats.',
    'inkscape': 'Draw vector graphics and edit SVG files.',
    'audacity': 'Edit and record audio.',
}
def executable(path):
    return path.is_file() and os.access(path,os.X_OK)

def snapshot(config):
    records={}
    owned=set()
    host=socket.gethostname()
    def add(key,description,evidence):
        records[key]=f'{description}\nHost: {host}\nEvidence: {evidence}'
    packages=Path(config.get('pacman_db','/var/lib/pacman/local'))
    for entry in packages.iterdir():
        if not entry.is_dir():
            continue
        fields={}
        for block in (entry/'desc').read_text(errors='replace').strip().split('\n\n'):
            header,_,value=block.partition('\n')
            fields[header]=value
        name=fields['%NAME%']
        commands=[line for line in (entry/'files').read_text(errors='replace').splitlines()
                  if re.fullmatch(r'usr/bin/[^/]+',line)]
        owned.update('/'+cmd for cmd in commands)
        add('Package · '+name,fields.get('%DESC%','')+' '+CAPABILITIES.get(name,''),
            f"pacman {name} {fields['%VERSION%']} · {entry}"+('\nCommands: '+' '.join(commands) if commands else ''))
    path_dirs=[Path(p) for p in ('/usr/bin','/usr/local/bin')]
    path_dirs.extend(Path(p).expanduser() for p in config.get('command_dirs',[]))
    for folder in dict.fromkeys(path_dirs):
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.name.startswith('.') or not executable(path) or str(path) in owned:
                continue
            key='Command · '+str(path)
            add(key,CAPABILITIES.get(path.name.casefold(),'Local executable or command shim'),str(path))
    desktop_dirs=[Path.home()/'.local/share/applications',Path('/usr/local/share/applications'),Path('/usr/share/applications')]
    for folder in reversed(desktop_dirs):
        if not folder.is_dir():continue
        for path in folder.glob('*.desktop'):
            parser=configparser.ConfigParser(interpolation=None,strict=False)
            try:
                parser.read(path,encoding='utf-8')
                section=parser['Desktop Entry']
            except (UnicodeError,configparser.Error,KeyError):
                continue
            key='Launcher · '+path.stem
            records.pop(key,None)
            if section.get('Type')!='Application' or section.getboolean('Hidden',fallback=False):continue
            name=section.get('Name',path.stem)
            add(key,'Desktop launcher for '+name+'. '+section.get('GenericName','')+' '+section.get('Comment',''),
                str(path)+' (launcher present)')
    for scope in (Path('/var/lib/flatpak/app'),Path.home()/'.local/share/flatpak/app'):
        if scope.is_dir():
            for path in scope.iterdir():
                current=path/'current'/'active'
                if current.is_dir():
                    add('Flatpak · '+str(path),CAPABILITIES.get(path.name.split('.')[-1].lower(),path.name),str(current))
    for pattern in config.get('portable_paths',[]):
        for filename in glob(os.path.expanduser(pattern)):
            path=Path(filename)
            if executable(path):
                add('Portable · '+str(path),CAPABILITIES.get(path.stem.lower(),path.stem),str(path))
    for tool in config.get('tools',[]):
        for filename in glob(os.path.expanduser(tool['pattern'])):
            path=Path(filename)
            if not executable(path):continue
            evidence=str(path)
            if 'component' in tool:
                component=path.parent/tool['component']
                if not component.is_file():continue
                evidence+=' and '+str(component.resolve())
            add('Tool · '+tool['name']+' · '+filename,tool['capabilities'],evidence)
    for pattern in config.get('python_environments',[]):
        for site in glob(os.path.expanduser(pattern)):
            for dist in metadata.distributions(path=[site]):
                name=dist.metadata.get('Name')
                if not name:continue
                add('Python · '+name+' · '+site,dist.metadata.get('Summary','') or name,
                    f'{site} · {name} {dist.version} (only in this environment)')
    return records

def sync(db,config,save):
    import hashlib
    records=snapshot(config)
    with db:
        previous=dict(db.execute('SELECT ref,stamp FROM docs WHERE source=?',(config['name'],)))
        for ref,text in records.items():
            stamp=hashlib.sha256(text.encode()).hexdigest()
            if previous.pop(ref,None)!=stamp:
                save(db,config['project'],config['name'],ref,stamp,text)
        db.executemany('DELETE FROM docs WHERE source=? AND ref=?',((config['name'],ref) for ref in previous))

def query_terms(text):
    words=re.findall(r'\w+',text.casefold())
    stop={'i','a','an','and','the','how','do','we','can','what','want','to','make','create','which','tools','tool','is','installed','for','are','available','on','my','pc','software'}
    words=list(dict.fromkeys('mesh' if w=='meshes' else w for w in words if w not in stop))
    return ' AND '.join('"'+w+'"' for w in words[:16])

def matches(db,text,limit=12):
    query=query_terms(text)
    if not query:
        return []
    rows=db.execute("""SELECT docs.ref,substr(docs.body,1,900),health.error FROM search
        JOIN docs ON docs.id=search.rowid LEFT JOIN health ON health.source=docs.source
        WHERE search MATCH ? AND (docs.source=? OR docs.source LIKE 'Host tools · %') ORDER BY bm25(search,5,1) LIMIT ?""",(query,SOURCE,limit))
    return [dict(tool=ref,details=body,cached=bool(error)) for ref,body,error in rows]
