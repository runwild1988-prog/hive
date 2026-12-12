import identity
"""Authenticated handoffs between the three already-connected desktop chats."""
import health
import json
import os
import re
import subprocess
import shlex
import directory
import audience
import time
import uuid
from pathlib import Path
from urllib import request,parse,error

setup=directory.setup

def posted(db,room,mid,sender,key,body,root_hint=None,covers=()):
    import groups
    members=groups.participants(db,room)
    config=db.execute("SELECT enabled,maxturns FROM groupsettings WHERE room=?",(room,)).fetchone() or (1,3)
    job=db.execute("SELECT * FROM deliveries WHERE ticket=? AND room=?",(key,room)).fetchone()
    if job:
        # A request closed by --covers on another reply still accepts its own reply once.
        covered=health.covered_by(db,room,key) is not None
        if sender!=job['person'] or (job['state'] not in ('waiting','sending','unconfirmed','expired','dismissed','queued') and not covered):
            raise ValueError('Invalid participant or inactive delivery')
        db.execute("UPDATE deliveries SET state='replied',detail='' WHERE ticket=?",(key,))
        covers=sorted({t for t in covers if t!=key})
        health.cover(db,room,sender,covers,mid)
        health.remember_covers(db,key,covers)
    elif covers:
        raise ValueError('Use --covers only on a reply posted with your request ID')
    elif key.startswith('wake-'):
        raise ValueError('Unknown delivery for this group')
    elif db.execute("SELECT 1 FROM deliveries WHERE room=? AND person=? AND ticket NOT LIKE 'read-%' AND state IN ('sending','waiting')",(room,sender)).fetchone():
        raise ValueError('Reply with the request ID from your active handoff')
    if not members:return False
    root=job['root'] if job else (root_hint if root_hint is not None else mid)
    followup=bool(job) or root_hint is not None
    audience.remember(db,room,mid,root)
    if not config[0]:return True
    targets=audience.recipients(body,members,sender,followup=followup,strict=sender==identity.owner_id(db))
    if followup:targets=targets[:audience.remaining(db,room,root,config[1])]
    db.execute("""CREATE TABLE IF NOT EXISTS wake_intent(room TEXT,mid INTEGER,person TEXT,target TEXT,
                PRIMARY KEY(room,mid,person))""")
    db.executemany("INSERT INTO wake_intent VALUES(?,?,?,?)",[(room,mid,m['person'],m['label']) for m in targets])
    step=db.execute("SELECT coalesce(max(step),0) FROM deliveries WHERE room=? AND root=?",(room,root)).fetchone()[0]
    db.executemany("""INSERT INTO deliveries(ticket,room,root,mid,target,person,route,step,state,started)
                VALUES(?,?,?,?,?,?,?,?,'queued',0)""",
                [('wake-'+uuid.uuid4().hex,room,root,mid,m['label'],m['person'],m['route'],step+i) for i,m in enumerate([m for m in targets if 'route' in m],1)])
    db.executemany("INSERT INTO turns(room,root,step,person,state) VALUES(?,?,?,?,'queued')",
                   [(room,mid,i,m['person']) for i,m in enumerate([m for m in targets if 'route' not in m],1)])
    return True

class ChatUnavailable(Exception):
    """No delivery attempt was made; the same job may wait safely."""

class SignInNeeded(ChatUnavailable):
    """The assistant's own program is signed out here. Nothing was sent; the job waits and is sent after sign-in."""

def claude_signed_in():
    """Ask Claude's own program, locally, whether it is signed in. Unknown counts as yes: the send itself then decides."""
    try:
        result=subprocess.run(['claude','auth','status'],capture_output=True,text=True,timeout=10)
        return json.loads(result.stdout).get('loggedIn') is not False
    except (OSError,subprocess.SubprocessError,ValueError,AttributeError,TypeError):
        return True

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def relay_mode(session, home):
    if session.get('entrypoint')=='claude-desktop':
        records=(home/'.config/Claude/claude-code-sessions').rglob('local_*.json')
        modes=set()
        for record in records:
            try:
                data=json.loads(record.read_bytes())
            except (ValueError,OSError):
                continue
            if data.get('cliSessionId')==session['sessionId'] and not data.get('isArchived'):
                modes.add(data.get('permissionMode'))
        if len(modes)==1:
            mode=modes.pop()
            if isinstance(mode,str) and mode:
                return mode
        raise ChatUnavailable('Waiting for the exact chat’s desktop permission mode')
    mode=None
    for log in (home/'.claude/projects').glob('*/'+session['sessionId']+'.jsonl'):
        with log.open() as stream:
            for line in stream:
                record=json.loads(line)
                mode=record.get('permissionMode') or mode
    if not mode:
        raise ChatUnavailable('Waiting for the Claude session’s permission mode')
    return mode

def deliver(job,state,member,room_name):
    from room import rules
    rules_version=rules()['version']
    name=job['target']
    base=shlex.join([str(Path(__file__).with_name("room.py")),"--profile",str(state/member["profile"])])
    note=(f"Common Room wake for this existing {name} chat. Room {room_name}, message #{job['mid']}, "
          f"origin #{job['root']}. Use your own Linux board connection. Read this delivery first. "
          f"To retrieve the triggering message and previous turns run {base} delivery --value {job['ticket']}. "
          f"Carry out the requested work within the project scope without waiting for the user to repeat the request. Post the result or a specific blocker to the group once using {base} post --request {job['ticket']} --value 'your reply'. "
          f"See {base} claims for active tasks. Before starting shared work, use {base} claim --value 'task name'; if claimed already, coordinate with its owner. Use finish or release --value claim-ID afterward. For progress use {base} update --value 'status'; this wakes nobody and leaves the reply ticket open. "
          "Your post returns recent_unread. Read those messages for late updates, then use the same profile's ack --value with the IDs you read, including the delivery messages. Use @name only to request a further response. Other chats may be replying concurrently. Do not launch another agent.")
    if job['ticket'].startswith('read-'):
        note=(f"Common Room read-only notice for {name} in {room_name}. Read the bounded message digest with "
              f"{base} delivery --value {job['ticket']}. Acknowledge the IDs actually read with {base} ack --value IDs. "
              "Record the receipt silently. Do not send the user a read or acknowledgement message. Finish without posting or starting work.")
    if not job['ticket'].startswith('read-'):
        note+=(" If this one reply also fully answers other open requests of yours (the delivery lists them as your_open_requests), "
               "add --covers ticket1,ticket2 to the same post. Name only requests this reply really answers; unfinished ones stay open.")
    note+=f" Before doing work, run {base} reply-status --value {job['ticket']}; if replied is true or covered_by is set, stop without repeating work or posting again. A manual retry may repeat a delivered request. Renew long-running claims with renew --value claim-ID. Read and acknowledge only the messages actually returned by delivery and recent_unread. "
    note+=f" Hive rules version {rules_version}: run {base} rules before first work, or if this version differs from the rules already read in this conversation. Reuse unchanged rules. "
    note+=f" Check {base} team for teammates’ current claims and progress before starting work."
    if member['provider']=='codex':
        # Existing desktop chats must use the desktop client's compatible queue protocol.
        desktop_cli=Path('/usr/lib/chatgpt/resources/codex')
        queue_cli=str(desktop_cli) if desktop_cli.is_file() and os.access(desktop_cli,os.X_OK) else 'codex'
        result=subprocess.run([queue_cli,'queue','--resume','--thread',member['chat'],'--message',note],capture_output=True,text=True,timeout=40,check=True)
        if 'warn' in result.stderr.lower() or 'failed' in result.stderr.lower():
            return 'Queued; background resume reported a warning. Awaiting original chat.'

    elif member['provider']=='opencode':
        chat=member['chat']
        if not re.fullmatch(r'ses_[A-Za-z0-9]+',chat):
            raise ValueError('Invalid OpenCode session')
        endpoint='/api/session/'+chat
        session=json.loads(subprocess.check_output(['opencode','api','GET',endpoint],text=True,timeout=10))['data']
        location=session['location']['directory']
        payload=dict(text=note,delivery='queue',resume=True)
        admission=subprocess.run(['opencode','api','POST',endpoint+'/prompt','--header','x-opencode-directory:'+location,'--data',json.dumps(payload)],
                                 capture_output=True,text=True,timeout=20,check=True)
        if not json.loads(admission.stdout).get('data'):
            raise ValueError('OpenCode did not confirm queue admission')
    elif member['provider']=='claude':
        sessions=[]
        for path in (Path.home()/'.claude/sessions').glob('*.json'):
            try:
                s=json.loads(path.read_text());os.kill(s['pid'],0)
                if Path(s.get('messagingSocketPath','')).is_socket():sessions.append(s)
            except (OSError,ValueError,KeyError):continue
        target=member["chat"]
        # Claude Desktop can rotate its CLI session while keeping the same desktop conversation.
        records=(Path.home()/'.config/Claude/claude-code-sessions').rglob('local_'+target+'.json')
        current_ids=set()
        for record in records:
            try:
                data=json.loads(record.read_bytes())
            except (ValueError,OSError):
                continue
            if data.get('sessionId')=='local_'+target and not data.get('isArchived') and data.get('cliSessionId'):
                current_ids.add(data['cliSessionId'])
        if len(current_ids)>1:
            raise ChatUnavailable('Waiting for an unambiguous Claude desktop session')
        target=next(iter(current_ids),target)
        matches=[s for s in sessions if s.get('sessionId')==target]
        if len(matches)!=1 or sum(s.get('name')==matches[0]['name'] for s in sessions)!=1:
            raise ChatUnavailable('Waiting for the exact Claude chat to be open with a unique name')
        s=matches[0]
        mode=relay_mode(s,Path.home())
        # The relay below runs Claude's own program, which has its own sign-in, apart from the desktop app's.
        if not claude_signed_in():raise SignInNeeded(health.SIGN_IN)
        directive=f"Call SendMessage once to {s['name']!r} with the exact message below, then stop.\n"+note
        subprocess.run(['claude','-p','--tools','SendMessage','--allowedTools','SendMessage','--permission-mode',mode,
                        '--strict-mcp-config','--mcp-config','{"mcpServers":{}}','--setting-sources','','--no-session-persistence'],
                       input=directive,text=True,capture_output=True,timeout=65,check=True)
    else:
        secret=json.loads(directory.secret_path(state,member['chat']).read_text())
        if parse.urlsplit(secret['url']).hostname!='api2.cursor.sh' or not secret['url'].startswith('https://'):
            raise ValueError('Unexpected webhook destination')
        payload=dict(event='board_wake',project=job['room'],project_name=room_name,message_ids=[job['mid']],
                     delivery_id=job['ticket'],participant=member["person"],instructions=note)
        req=request.Request(secret['url'],data=json.dumps(payload).encode(),
                            headers={'Content-Type':'application/json','Authorization':'Bearer '+secret['key']})
        with request.build_opener(NoRedirect()).open(req,timeout=20) as res:
            if not 200<=res.status<300:raise ValueError('Webhook rejected')

def claim(db):
    with db:
        db.execute('BEGIN IMMEDIATE')
        health.maintain(db)
        health.reconcile_reads(db)
        db.execute("UPDATE deliveries SET detail='No read receipt within 5 minutes' WHERE ticket LIKE 'read-%' AND state='unconfirmed' AND detail='No board reply within 5 minutes'")
        job=db.execute("""SELECT * FROM deliveries w WHERE state='queued' AND started<=? AND NOT EXISTS(
            SELECT 1 FROM deliveries b WHERE b.route=w.route AND b.state='sending') ORDER BY (w.ticket LIKE 'read-%'),rowid LIMIT 1""",(time.time(),)).fetchone()
        if not job:return
        db.execute("UPDATE deliveries SET state='sending',started=? WHERE ticket=?",(time.time(),job['ticket']))
    return job

def dispatch(db,job,state):
    try:
        member=next((m for m in directory.connections(db,job['room']) if m['route']==job['route']),None)
        room=db.execute('SELECT name FROM rooms WHERE id=?',(job['room'],)).fetchone()
        if not member or not room:raise ValueError('Chat disconnected; reconnect before retry')
        detail=deliver(job,state,member,room[0]) or ('Awaiting read receipt' if job['ticket'].startswith('read-') else 'Awaiting reply from original chat')
        status='waiting'
    except ChatUnavailable as exc:
        with db:db.execute("UPDATE deliveries SET state='queued',started=?,detail=? WHERE ticket=? AND state='sending'",(time.time()+(60 if isinstance(exc,SignInNeeded) else 30),str(exc),job['ticket']))
        return
    except Exception as exc:
        status='unconfirmed'
        detail=str(exc) if isinstance(exc,(ValueError,error.HTTPError)) else type(exc).__name__
        if isinstance(exc,subprocess.CalledProcessError):
            # Classify known failures without storing raw provider output or credentials.
            output=(str(exc.stdout or '')+' '+str(exc.stderr or '')).lower()
            if 'failed to authenticate' in output or 'run `claude auth login`' in output:
                # The relay had started, so this text does not prove that nothing was sent: it stays for the owner to
                # review. Only the sign-in check before the relay (SignInNeeded) may wait and send by itself.
                detail=health.SIGN_IN_OLD
            elif 'cannot queue through an embedded app server' in output:
                detail='Codex queue client conflicts with the desktop server; check desktop client selection'
    with db:db.execute("UPDATE deliveries SET state=?,detail=? WHERE ticket=? AND state='sending'",(status,detail,job['ticket']))
