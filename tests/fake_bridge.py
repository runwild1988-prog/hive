import json,sys,time,os
r=json.load(sys.stdin)
if os.environ.get('HIVE_FIXTURE_LOG'):
 with open(os.environ['HIVE_FIXTURE_LOG'],'a') as f:f.write(json.dumps(r)+'\n')
def group(id,name):return dict(id=id,name=name,issues=[],claims=[dict(id=7,title='Demo task',name='Demo chat',stale=False)] if os.environ.get('HIVE_FIXTURE_CLAIM') and id=='test' else [],responders=['Demo chat'])
new=os.environ.get('HIVE_FIXTURE_NEW')  # a marker file: absent means this computer has not been set up
ais=[dict(id='claude',name='Claude Code',found=True),dict(id='grok',name='Grok Build',found=bool(os.environ.get('HIVE_FIXTURE_GROK')),page='https://example.invalid/get',command='install-grok')]
if r['op']=='heretic':value=dict(available=True,models=[],chats=[])
elif r['op']=='delay':time.sleep(30);value={}
elif r['op']=='phone':
 on=os.environ.get('HIVE_FIXTURE_PHONE','/nonexistent')
 if r['action']=='enable':open(on,'w').close()
 if r['action']=='disable' and os.path.exists(on):os.remove(on)
 value=dict(available=True,on=os.path.exists(on),listen=r.get('listen','local'),address=r.get('address',''),link=r.get('address',''),port=47930,pairing=r['action']=='pair',devices=[dict(id='ab12',name='Demo phone',created=1796800000,seen=1796800000)] if r['action']=='status' and os.path.exists(on) else [])
 if r['action']=='pair':value.update(code='123456',minutes=10,qr='')
 if r['action']=='pair' and not os.path.exists(on):value=dict(error='Turn phone access on first.')
elif r['op']=='sign-in':value=dict(started=True,name='Claude',command='claude auth login')
elif r['op']=='guide' and os.path.exists(os.environ.get('HIVE_FIXTURE_SIGNED_OUT','/nonexistent')):value=[dict(level='problem',title='Claude is signed out on this computer',detail='1 request to Claude chats is waiting.',go='sign-in-claude',label='Sign in to Claude')]
elif r['op']=='guide' and r.get('home'):value=[dict(level='problem',title='Messages are not being delivered',detail='The background service is not running.',go='Activity',label='Open Activity')]
elif r['op']=='guide':value=[dict(level='tip',title='1 older request never got an answer',detail='It is in another project.',go='Activity',label='Open Activity')]
elif r['op']=='setup-status':value=dict(ready=not new or os.path.exists(new),owner='' if new else 'Demo owner',ais=ais)
elif r['op']=='setup':
 open(new,'w').close();value=dict(ready=True,owner=r['name'],ais=ais)
elif r.get('action')=='summary':value=dict(rooms=[group('test','Demo project'),group('other','Other project')],unread=[],total=0,issues=0)
elif r.get('action') in ('history','inbox'):value=[dict(id=1,name='Demo chat',body='A saved message.',readBy=[],attachments=[],kind='message')]
elif r.get('action')=='settings':value=dict(existing=[],catalog=[],names=[],providers=[],enabled=True,maxturns=3,refresh=8,limits=dict(read_delay=0,reply_timeout=300,expiry_hours=168,claim_hours=48))
elif r.get('action')=='mark-room':value=dict(marked=3,undo='take-back')
elif r['op']=='briefs':value=[dict(id='b1',title='Garden plan',revision=2,characters=40000)]
elif r['op']=='brief-open':value=dict(id='b1',title='Garden plan',revision=2,characters=12,text='Beds, south.')
elif r['op']=='brief-save':value=dict(id=r.get('id') or 'b2',revision=(r.get('base_revision') or 0)+1,characters=len(r['body']),**(dict(asked=9) if r.get('ask') else {}))
elif r['op']=='brief-ask':value=dict(id=r['id'],revision=r['revision'],asked=9)
elif r['op']=='connectors':value=dict(available=True,chats=[dict(chat='Demo chat',person='p1',provider='claude',command='claude mcp add hive-test -- x',state='connected' if os.path.exists(os.environ.get('HIVE_FIXTURE_CONNECTED','/nonexistent')) else 'no',can=True,why='',reach='every Claude Code chat opened in /work')])
elif r['op']=='connect':open(os.environ['HIVE_FIXTURE_CONNECTED'],'w').close();value=dict(state='connected',chat='Demo chat',changed=True)
elif r['op']=='undo':value=dict(restored=3,late=0)
elif r.get('action')=='post':time.sleep(.25);value={'id':2}
elif r['op']=='context':value=dict(projects={'test':'Demo knowledge'})
elif r['op']=='start-project':value=dict(room='fresh',name=r['name'],draft='held goal')
elif r['op']=='knowledge':value=[dict(title='Example capability',body='A reusable tool',ref='note/demo')]
else:value={}
print(json.dumps(value))
