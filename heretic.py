"""Optional cloud coding workspace through the installed OpenCode engine.

This adapter never installs a model or auto-approves a tool. Only sessions it
created are writable. Credentials enter OpenCode over stdin, never argv or logs.
"""
import json, os, re, shutil, subprocess, uuid
from urllib.parse import urlencode
from pathlib import Path
PROVIDERS = ('nano-gpt', 'openrouter')

def run(args, payload=None):
    p = subprocess.run(['opencode', *args], input=payload, capture_output=True, text=True, timeout=35)
    if p.returncode:
        raise ValueError('The cloud coding engine could not complete this request. Check its connection and try again.')
    return p.stdout

def api(method, path, body=None, raw=False):
    args=['api',method,path]
    if body is not None: args += ['--data',json.dumps(body)]
    output=run(args)
    if not output.strip():return None
    value=json.loads(output)
    if isinstance(value,dict) and value.get('_tag'):
        raise ValueError('The coding engine rejected this request. Refresh before retrying.')
    if raw:return value
    if not isinstance(value,dict) or 'data' not in value:raise ValueError('The coding engine did not confirm this request.')
    return value['data']

def owns(chat):
    if not isinstance(chat,str) or not re.fullmatch(r'ses[a-zA-Z0-9_-]+',chat):raise ValueError('Choose a Heretic chat first.')
    info=api('GET','/api/session/'+chat)
    if not info.get('metadata',{}).get('hiveHeretic'):raise ValueError('This is not a Heretic chat. Existing CCW chats are left unchanged.')
    return info

def models():
    result=[]
    for m in api('GET','/api/model?'+urlencode({'location[directory]':str(Path.home())})):
        if m.get('providerID') not in PROVIDERS or not m.get('enabled'):continue
        name=m['providerID']+'/'+m['id']; label=(name+' '+m.get('name','')).lower()
        rate=(m.get('cost') or [{}])[0]
        result.append(dict(id=name,label=m.get('name',m['id'])+' · '+m['providerID']+('' if m.get('capabilities',{}).get('tools') else ' · chat only'),tools=bool(m.get('capabilities',{}).get('tools')),
            uncensored=any(t in label for t in ('heretic','abliterat','uncensor','decensor')),
            released=m.get('time',{}).get('released',0),
            price=('${:g} in / ${:g} out per 1M tokens'.format(rate['input'],rate['output']) if 'input' in rate and 'output' in rate else 'Price unavailable—check your provider')))
    return sorted(result,key=lambda m:(-m['released'],m['label'].lower()))

def model_ref(value):
    selected=next((m for m in models() if m['id']==value),None)
    if not selected:raise ValueError('Choose an available cloud model first.')
    if not selected['tools']:raise ValueError('This model cannot call coding tools. Choose a model without the chat-only label.')
    provider,model=value.split('/',1)
    return dict(providerID=provider,id=model)

def engine_status():
    setup=dict(url='https://opencode.ai/docs',command='npm install -g @opencode/cli')
    if not shutil.which('opencode'):
        return dict(available=False,setup=setup,message='Install OpenCode 2, the cloud coding engine. This does not download an LLM.')
    try:
        version=run(['--version']).strip()
        match=re.search(r'(\d+)\.\d+',version)
        if not match or int(match[1])<2:
            return dict(available=False,setup=setup,message='Heretic needs OpenCode 2 or newer. Open the installation guide to upgrade your existing engine.')
    except (OSError,ValueError,subprocess.SubprocessError):
        return dict(available=False,setup=setup,message='OpenCode was found but could not start. Check its installation, then check again.')
    return dict(available=True,setup=setup,version=version)

def handle(data):
    action=data.get('action','catalog')
    if not shutil.which('opencode'):
        return engine_status()
    if action=='catalog':
        status=engine_status()
        if not status['available']:return status
        return dict(**status,models=models(),chats=chats())
    if action=='chats':return dict(chats=chats())
    if action=='connect':
        provider=data.get('provider'); key=str(data.get('key','')).strip()
        if provider not in PROVIDERS or not key:raise ValueError('Choose a provider and paste its API key.')
        entry=dict(id='hive-'+uuid.uuid4().hex,integrationID=provider,label='Hive Heretic',active=True,value=dict(type='key',key=key))
        run(['auth','import'],json.dumps([entry]))
        return dict(saved=True,message='Key saved in OpenCode. Refresh models; your provider verifies it on the first request.')
    if action=='new':
        model=model_ref(data.get('model'))
        root=Path(data.get('folder') or Path.home()/'Hive Projects'/'Heretic').expanduser()
        if not root.is_absolute():raise ValueError('Use a full workspace folder path.')
        root.mkdir(parents=True,exist_ok=True)
        request=str(data.get('request',''))
        if not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}',request):raise ValueError('A stable new-chat request is required.')
        result=api('POST','/api/session',dict(id='ses_hive_'+request,title='Heretic · '+model['id'],agent='build',location=dict(directory=str(root)),model=model,metadata=dict(hiveHeretic=True)))
        return dict(chat=result['id'],chats=chats())
    chat=data.get('chat');info=owns(chat);path='/api/session/'+chat
    if action=='read':
        messages=api('GET',path+'/message?limit=100&order=desc'); records=[]
        for m in reversed(messages):
            if m.get('type') not in ('user','assistant'):continue
            if m.get('type')=='user':text=m.get('text') or m.get('payload',{}).get('text','')
            else:
                text='\n\n'.join(p.get('text','') if p.get('type')=='text' else ('Tool: '+p.get('name','tool')+' · '+str(p.get('state',{}).get('status','working'))) if p.get('type')=='tool' else '' for p in m.get('content',[]))
                if m.get('error'):text+='\nProvider error: '+str(m['error'].get('message','Request failed'))[:600]
            if text.strip():records.append(dict(id=m['id'],role=m['type'],text=text))
        times=info.get('time',{})
        return dict(chat=chat,messages=records,permissions=api('GET',path+'/permission'),working=(times.get('busy') or 0)>(times.get('idle') or 0),model=info['model']['providerID']+'/'+info['model']['id'],cost=info.get('cost'))
    if action=='model':
        desired=model_ref(data.get('model'));api('POST',path+'/model',dict(model=desired))
        current=owns(chat)['model']
        if any(current.get(k)!=v for k,v in desired.items()):raise ValueError('Model switch was not confirmed.')
        return dict(changed=True)
    if action=='send':
        if info['model']['providerID'] not in PROVIDERS:raise ValueError('Select a cloud model before sending.')
        text=str(data.get('text','')).strip();request=str(data.get('request',''))
        if not text or len(text)>20000:raise ValueError('Send between 1 and 20,000 characters.')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}',request):raise ValueError('A stable message request is required.')
        result=api('POST',path+'/prompt',dict(id='msg_hive_'+request,text=text,delivery='queue',resume=True))
        return dict(queued=result['id'])
    if action=='stop':return api('POST',path+'/interrupt?resume=false',raw=True)
    if action=='permission':
        pending=api('GET',path+'/permission');rid=data.get('permission');decision=data.get('decision')
        if decision not in ('once','reject') or not any(p['id']==rid for p in pending):raise ValueError('That approval is no longer pending.')
        api('POST',path+'/permission/'+rid+'/reply',dict(decision=decision),raw=True);return dict(answered=True)
    raise ValueError('Unknown Heretic action.')

def chats():
    return [dict(id=s['id'],title=s.get('title','Heretic chat')) for s in sorted(api('GET','/api/session'),key=lambda s:s.get('time',{}).get('updated',0),reverse=True) if s.get('metadata',{}).get('hiveHeretic')]
