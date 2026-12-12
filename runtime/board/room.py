#!/usr/bin/env python3
import identity
"""Local Common Room store and chat adapter. One database, room-scoped identities."""
from contextlib import closing
import health
import directory
import shutil
import awareness
import tasks
import groups
import attachments
import existing
import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import uuid
from pathlib import Path

os.umask(0o077)
ROOT=Path(__file__).resolve().parent
SHIPPED=ROOT.parent.name=="runtime"
def kept(new,old):
    return old if old.exists() and not new.exists() else new
_state_home=Path(os.environ.get("XDG_STATE_HOME") or Path.home()/".local/state")/"hive"
STATE = Path(os.environ.get("COMMON_ROOM_STATE") or (kept(_state_home/"board",Path.home()/".local/state/common-room") if SHIPPED else Path.home()/".local/state/common-room"))
if SHIPPED:
    _config_home=Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")/"hive"
    _old_mind=Path.home()/"AI Projects/The Hive Mind"
    for _key,_new,_old in [
        ("HIVEDOT_STATE",_state_home/"knowledge",Path.home()/".local/state/hivedot"),
        ("HIVEDOT_CONFIG",_config_home/"sources.json",_old_mind/"sources.json"),
        ("HIVEDOT_WORKERS",_config_home/"workers.json",_old_mind/"workers.json"),
        ("HIVEDOT_DISCOVERY",_config_home/"discovery.json",_old_mind/"discovery.json")]:
        os.environ.setdefault(_key,str(kept(_new,_old)))

TRIO = "vlogger-team"
UNREAD = """m.sender!=:me AND (m.recipient IS NULL OR m.recipient=:me)
AND NOT EXISTS(SELECT 1 FROM receipts a WHERE a.room=m.room AND a.mid=m.id AND a.person=:me)"""
SCHEMA = """
CREATE TABLE rooms(id TEXT PRIMARY KEY,name TEXT NOT NULL);
CREATE TABLE members(room TEXT,id TEXT,name TEXT,active INT,secret TEXT,PRIMARY KEY(room,id));
CREATE TABLE messages(room TEXT,id INTEGER,sender TEXT,recipient TEXT,body TEXT,created TEXT,request TEXT,
PRIMARY KEY(room,id),UNIQUE(room,sender,request));
CREATE TABLE receipts(room TEXT,mid INTEGER,person TEXT,PRIMARY KEY(room,mid,person));
"""
def rules():
    text=(ROOT/'RULES.md').read_text()
    return dict(version=hashlib.sha256(text.encode()).hexdigest(),text=text)

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def initialize(source):
    try:from legacy_local import initialize as import_legacy
    except ImportError:raise ValueError("Legacy import is not part of this distribution; use bootstrap for a new board")
    return import_legacy(source)

def recent_unread(db,room,me):
    rows=db.execute("""SELECT m.id,p.name,m.body,m.created FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender
              WHERE m.room=:room AND m.id IN (SELECT id FROM messages WHERE room=:room
              AND (recipient IS NULL OR recipient=:me) ORDER BY id DESC LIMIT 10) AND """+UNREAD+" ORDER BY m.id",
              dict(room=room,me=me))
    return [dict(r,attachments=attachments.items(db,room,r["id"])) for r in rows]

def hive_request(action,room,person,**fields):
    import subprocess
    adapter=(Path(os.environ['HIVE_MIND_SOURCE']) if os.environ.get('HIVE_MIND_SOURCE') else ROOT.parent/'mind' if SHIPPED else Path.home()/'AI Projects/The Hive Mind')/'board_bridge.py'
    try:
        result=subprocess.run([sys.executable,str(adapter)],input=json.dumps(dict(action=action,room=room,person=person,**fields)),
                              capture_output=True,text=True,timeout=({"video-export-qa":520,"x299-video-decode":180}.get(fields.get("name"),15)) if action=="worker" else 1,check=True)
        return json.loads(result.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        if action=="note":
            raise ValueError("HiveDot could not save this note")
        return None

def room_members(db,room):
    return groups.participants(db,room)

def run(args):
    if args.action=="bootstrap":
        if args.profile:raise ValueError("Setup is a local owner action")
        from bootstrap import create
        return create(STATE,args.value)
    if args.action=="init":
        initialize(Path(args.room).resolve())
        return {"ok":True}
    with closing(health.connect(STATE/"room.db")) as db:
        return run_connected(args,db)

def run_connected(args,db):
    room=args.room
    me=identity.owner_id(db)
    if args.profile:
        p=json.loads(Path(args.profile).read_text())
        room,me=p["room"],p["person"]
        row=db.execute("SELECT secret FROM members WHERE room=? AND id=? AND active=1",(room,me)).fetchone()
        if not row or not row[0] or not secrets.compare_digest(digest(p["token"]),row[0]):
            raise ValueError("Invalid chat connection")
        if args.action not in ("inbox","post","post-only","wake","ack","delivery","reply-status","rules","brief-save","brief-read","brief-list","update","claim","finish","release","claims","renew","team","hive-note","hive-software","hive-search","hive-worker"):
            raise ValueError("Unsupported chat action")
    if args.action=="rules":return rules()
    if args.action=="diagnostics":
        import diagnostics
        return diagnostics.report(db)
    groups.setup(db)
    attachments.setup(db)
    existing.setup(db)
    tasks.setup(db)
    awareness.setup(db)
    health.setup(db)
    if args.action=='undo':
        import undo
        return undo.apply(db,args.value)
    if args.action in ('retry','dismiss'):return health.recover(db,room,args.value,args.action)
    if args.action=='renew':
        with db:
            row=db.execute('SELECT owner FROM task_claims WHERE room=? AND claim_id=?',(room,int(args.value))).fetchone()
            if not row or (row[0]!=me and me!=identity.owner_id(db)):raise ValueError('Only the claim owner or board owner can renew a claim')
            db.execute("INSERT OR REPLACE INTO claim_renewals VALUES(?,?,strftime('%s','now'))",(room,int(args.value)))
        return {'ok':True}
    if args.action=="mark-all": return groups.mark_all(db,UNREAD)
    if args.action in ("new-chat","configure"): return groups.configure(db,STATE,room,json.loads(args.value),args.action=="new-chat")
    if args.action=="preview":
        from audience import recipients
        return [m['label'] for m in recipients(args.value,room_members(db,room),me,strict=True)] if groups.info(db,room)['enabled'] else []
    if args.action=="settings":
        info=groups.info(db,room)
        info["catalog"]=[dict(**item,ready=item["provider"]!="grok" or directory.secret_path(STATE,item["chat"]).exists()) for item in directory.catalogue(db).values()]
        return info
    if args.action=="hook":
        return directory.set_hook(db,STATE,args.value,json.load(sys.stdin))
    if args.action=="delete":
        with db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("SELECT 1 FROM rooms WHERE id=? AND name=?",(room,args.value)).fetchone():raise ValueError("Group changed. Reopen its settings.")
            profiles=[r['profile'] for r in directory.connections(db,room)]
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='project_briefs'").fetchone():
                db.execute("DELETE FROM project_briefs WHERE room=?",(room,))
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_intent'").fetchone():
                db.execute("DELETE FROM wake_intent WHERE room=?",(room,))
            for table in ("room_limits","claim_renewals","read_jobs","task_claims","post_kinds","deliveries","turns","engines","connections","groupsettings","post_threads","attachments","receipts","messages","members"):
                db.execute(f'DELETE FROM {table} WHERE room=?',(room,))
            db.execute('DELETE FROM rooms WHERE id=?',(room,))
        folder=STATE/"attachments"/hashlib.sha256(room.encode()).hexdigest()
        if folder.exists():shutil.rmtree(folder)
        for profile in profiles:(STATE/profile).unlink(missing_ok=True)
        return {"ok":True}
    ctx=dict(me=me,room=room,sender=args.sender)
    if args.action=="summary":
        rows=db.execute("SELECT m.room,m.sender,p.name,count(*) AS n FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender WHERE "+UNREAD+" GROUP BY m.room,m.sender ORDER BY max(m.created) DESC",ctx)
        unread=[dict(r) for r in rows]
        rooms=[dict(r) for r in db.execute("SELECT id,name FROM rooms ORDER BY id!=?,name",(TRIO,))]
        for item in rooms:
            item["claims"]=tasks.active(db,item["id"])
            item["issues"]=health.issues(db,item["id"])
            item["last"]=db.execute("SELECT max(created) FROM messages WHERE room=?",(item["id"],)).fetchone()[0]
            settings=groups.info(db,item['id'])
            if settings['existing']:
                wake=db.execute("SELECT mid,target,state,detail FROM deliveries WHERE room=? ORDER BY mid DESC,step DESC LIMIT 1",(item["id"],)).fetchone()
                item['wake']=dict(wake) if wake else None
                if wake:
                    item['wakeTargets']=[dict(r) for r in db.execute("SELECT target,state,detail FROM deliveries WHERE room=? AND mid=? ORDER BY step",(item['id'],wake['mid']))]
            item['linked']=settings['names']
            item['responders']=settings['participant_names'] if settings['enabled'] else []
        return dict(issues=sum(len(r["issues"]) for r in rooms),refresh=groups.refresh_seconds(db),unread=unread,rooms=rooms,total=sum(r["n"] for r in unread))
    if not db.execute("SELECT 1 FROM members WHERE room=? AND id=?",(room,me)).fetchone():
        raise ValueError("Unknown room")
    if args.action=="mark-room":return groups.mark_all(db,UNREAD,room)
    if args.action in ('brief-save','brief-read','brief-list'):
        import briefs
        briefs.setup(db)
        if args.action=='brief-save':return briefs.save(db,room,me,args.value,args.request)
        if args.action=='brief-read':return briefs.read(db,room,args.value)
        return briefs.listing(db,room)
    if args.action=="team":return awareness.context(db,room)
    if args.action=="claims":return tasks.active(db,room)
    if args.action in ("history","inbox","search"):
        clause=" AND "+UNREAD if args.action=="inbox" else ""
        if args.sender: clause+=" AND m.sender=:sender"
        before=getattr(args,"before",None)
        if before is not None and args.action!="inbox":
            ctx["before"]=int(before);clause+=" AND m.id<:before"
        if args.action=="search":
            words=args.value.split()[:8]
            if not words:raise ValueError("Enter something to search for")
            for i,word in enumerate(words):
                ctx["w%d"%i]="%"+word.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
                clause+=" AND (m.body LIKE :w%d ESCAPE '\\' OR p.name LIKE :w%d ESCAPE '\\')"%(i,i)
        query="""SELECT m.id,p.name,m.body,m.created FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender WHERE m.room=:room"""+clause
        rows=db.execute(query+(" ORDER BY m.id LIMIT 10" if args.action=="inbox" else " ORDER BY m.id DESC LIMIT 30"),ctx)
        result=[dict(r,attachments=attachments.items(db,room,r["id"])) for r in rows]
        if args.action in ("history","search"):
            for m in result:
                kind=db.execute("SELECT kind FROM post_kinds WHERE room=? AND mid=?",(room,m["id"])).fetchone()
                m["kind"]=kind[0] if kind else "message"
                if m["kind"]=="update" and db.execute("SELECT 1 FROM read_jobs WHERE room=? AND mid=? LIMIT 1",(room,m["id"])).fetchone():
                    m["kind"]="read-notice"
                m["readBy"]=[r[0] for r in db.execute("""SELECT p.name FROM receipts a JOIN members p ON p.room=a.room AND p.id=a.person
                     JOIN messages m ON m.room=a.room AND m.id=a.mid WHERE a.room=? AND a.mid=? AND a.person!=m.sender ORDER BY p.name""",(room,m['id']))]
        return result if args.action=="inbox" else result[::-1]
    if args.action=="hive-worker":
        name=(args.value or "orange-pi-health").strip()
        job=args.request or uuid.uuid4().hex
        report=hive_request("worker",room,me,name=name,job=job,media=args.evidence)
        if report is None:raise ValueError("Worker unavailable. Check the room and worker name; retry with the same request ID.")
        return report
    if args.action=="hive-software":
        tools=hive_request("software",room,me,query=args.value)
        if tools is None:raise ValueError("HiveDot software inventory unavailable")
        return {"matches":tools}
    if args.action=="hive-search":
        # A chat searches the shared knowledge of its own project; the knowledge side enforces that boundary.
        found=hive_request("search",room,me,query=args.value)
        if found is None:raise ValueError("Shared knowledge is not connected for this project")
        return {"results":found}
    if args.action=="hive-note":
        if not args.profile:
            raise ValueError("Use your connected chat profile")
        ref=hive_request("note",room,me,text=args.value,evidence=args.evidence,supersedes=args.supersedes)
        if not ref:raise ValueError("HiveDot notes are unavailable for this room")
        return {"ref":ref}
    if args.action=="ack":
        ids=[int(i) for i in args.value.split(",") if i]
        if len(ids)>100: raise ValueError("Too many IDs")
        with db:
            db.executemany("INSERT OR IGNORE INTO receipts SELECT m.room,m.id,:me FROM messages m WHERE m.room=:room AND m.id=:mid AND "+UNREAD,({**ctx,"mid":i} for i in ids))
            health.reconcile_reads(db)
        if args.profile:
            hive_request("ack",room,me,ids=ids)
        return {"ok":True}
    if args.action=="reply-status":
        job=db.execute("SELECT person,state FROM deliveries WHERE ticket=? AND room=?",(args.value,room)).fetchone()
        if not job or job['person']!=me:raise ValueError("Unknown delivery for this chat")
        reply=db.execute("SELECT id FROM messages WHERE room=? AND sender=? AND request=?",(room,me,args.value)).fetchone()
        status=dict(replied=reply is not None,message_id=reply['id'] if reply else None,state=job['state'])
        covering=None if reply else health.covered_by(db,room,args.value)
        if covering is not None:status['covered_by']=covering
        return status
    if args.action=="delivery":
        job=db.execute("SELECT root,mid,person FROM deliveries WHERE ticket=? AND room=?",(args.value,room)).fetchone()
        if not job or job['person']!=me:raise ValueError("Unknown delivery for this chat")
        rows=db.execute("""SELECT m.id,p.name,m.body FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender
              WHERE m.room=? AND m.recipient IS NULL AND (m.id IN (?,?) OR m.request IN(SELECT ticket FROM deliveries WHERE room=m.room AND root=?))
              ORDER BY m.id DESC LIMIT 10""",(room,job['root'],job['mid'],job['root']))
        result=[dict(r,attachments=attachments.items(db,room,r['id'])) for r in rows][::-1]
        batch=db.execute('SELECT mid FROM read_batch WHERE ticket=? ORDER BY mid LIMIT 10',(args.value,)).fetchall()
        if batch:
            ids=[r[0] for r in batch]
            result=[dict(r,attachments=attachments.items(db,room,r['id'])) for r in db.execute(
                'SELECT m.id,p.name,m.body FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender WHERE m.room=? AND (m.recipient IS NULL OR m.recipient=?) AND m.id IN ('+','.join('?' for _ in ids)+') ORDER BY m.id',(room,me,*ids))]
        elif not args.value.startswith('read-'):
            present={r['id'] for r in result}
            result.extend(r for r in recent_unread(db,room,me) if r['id'] not in present and len(result)<10)
        if result:
            result[-1]['rules_version']=rules()['version']
            result[-1]['team']=awareness.context(db,room)
            if not args.value.startswith('read-'):
                others=[dict(ticket=r[0],message=r[1]) for r in db.execute("SELECT ticket,mid FROM deliveries WHERE room=? AND person=? AND ticket LIKE 'wake-%' AND ticket!=? AND state IN ('waiting','sending','unconfirmed','queued') ORDER BY mid DESC LIMIT 10",(room,me,args.value))]
                if others:result[-1]['your_open_requests']=others
            result[-1]['software_lookup']='Before downloading or building a tool, run hive-software --value with its name or capability to check this PC.'
            trigger=next((row for row in result if row['id']==job['mid']),None)
            if args.profile and trigger:
                brief=hive_request("brief",room,me,mid=job['mid'],body=trigger['body'])
                if brief is not None:
                    result[-1]['hive']={"sources":brief,"notes":"For reusable tools, decisions or verified results, run hive-note --value with what matters and its evidence."}
        return result
    if args.action in ("post","post-only","wake","update","claim","finish","release"):
        if (args.request or "").startswith("read-"):raise ValueError("Read notice: acknowledge with ack, without posting a reply")
        action={"wake":"post","post-only":"update"}.get(args.action,args.action)
        if args.profile and args.action=="post" and not (args.request or "").startswith("wake-"):
            action="update"
        if action!="post" and (args.to_chat or (args.request or "").startswith("wake-")):
            raise ValueError("Use post with the ticket for a wake reply; use a separate request ID for a quiet update")
        if action in ("claim","release","finish") and args.attach:raise ValueError("Use an update to attach files")
        body=args.value.strip()
        paths=[attachments.source(v) for v in args.attach]
        if (not body and not paths) or len(body)>20000: raise ValueError("Enter 1–20000 characters")
        route_body=body
        if args.to_chat:
            if args.profile:raise ValueError("Use @name from a connected chat")
            route_body="@"+args.to_chat
            body=route_body+" "+body
        key=args.request or uuid.uuid4().hex
        covers=sorted({t.strip() for t in (getattr(args,"covers","") or "").split(",") if t.strip()}-{args.request})
        if covers and action!="post":raise ValueError("Use --covers only on a reply posted with your request ID")
        if action in ("release","finish"):key=f"{action}-{int(body)}"
        with db:
            db.execute("BEGIN IMMEDIATE")
            member=db.execute("SELECT active,secret FROM members WHERE room=? AND id=?",(room,me)).fetchone()
            if not member or not member[0] or (args.profile and member[1]!=digest(p["token"])):raise ValueError("Chat disconnected")
            old=db.execute("SELECT id,body FROM messages WHERE room=? AND sender=? AND request=?",(room,me,key)).fetchone()
            if old:
                kind=db.execute("SELECT kind FROM post_kinds WHERE room=? AND mid=?",(room,old["id"])).fetchone()
                if (kind[0] if kind else "post")!=action and not (args.profile and args.action=="post" and action=="update" and not kind):raise ValueError("Request already used")
                if action=="claim":body="Claimed: "+" ".join(body.split())
                if action in ("release","finish"):
                    if key!=f"{action}-{body}":raise ValueError("Request already used")
                    body=old["body"]
                if old["body"]!=body or [a["name"] for a in attachments.items(db,room,old["id"])]!=[p.name for p in paths]: raise ValueError("Request already used")
                # A repeat must name the same covered requests as the stored reply; coverage is never added or dropped on a repeat.
                if ",".join(covers)!=health.requested_covers(db,key): raise ValueError("Request already used")
                return dict(id=old["id"],recent_unread=recent_unread(db,room,me),team=awareness.context(db,room)) if args.profile else {"id":old["id"]}
            if args.profile and args.action=="post" and action=="update" and "@" in route_body:
                from audience import recipients
                if recipients(route_body,room_members(db,room),me,followup=True,strict=True):
                    action="post"
            if args.to_chat:
                config=groups.info(db,room)
                choices=config['participant_names']
                if not config['enabled'] or args.to_chat not in choices:
                    raise ValueError("That chat is no longer available in this group")
            mid=db.execute("SELECT coalesce(max(id),0)+1 FROM messages WHERE room=?",(room,)).fetchone()[0]
            if action in ("claim","release","finish"):
                body=tasks.modify(db,room,me,action,body,mid)
            db.execute("INSERT INTO messages VALUES(?,?,?,NULL,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'),?)",(room,mid,me,body,key))
            if action!="post":db.execute("INSERT INTO post_kinds VALUES(?,?,?)",(room,mid,action))
            elif not existing.posted(db,room,mid,me,key,route_body,covers=covers): groups.schedule(db,room,mid,me,route_body)
            if args.action in ("post","wake"):awareness.enqueue(db,room,mid,me,route_body)
            elif action in ("claim","release","finish"):awareness.enqueue(db,room,mid,me,"")
            attachments.store(db,STATE,room,mid,paths)
        return dict(id=mid,recent_unread=recent_unread(db,room,me),team=awareness.context(db,room)) if args.profile else {"id":mid}
    if args.action=="invite":
        member=next((m for m in directory.connections(db,room) if m["label"]==args.value),None)
        if not member:raise ValueError("Select a connected chat")
        import shlex,subprocess
        cli=shlex.quote(str(Path(__file__).resolve()))
        profile=shlex.quote(str(STATE/member["profile"]))
        base=f"{cli} --profile {profile}"
        prompt=f"Read {base} rules before first work and when the rules version changes. You are connecting this existing {args.value} chat to Common Room group {room}. On this PC run {base} inbox to read up to ten relevant unread messages. Acknowledge only messages you read with {base} ack --value 1,2 (substitute actual IDs). Use claims to see active tasks, claim --value task-name before working, and finish or release --value claim-ID afterward. Use post-only --value 'progress' to share without waking anyone. Use wake --value '@name handoff' to request a reply, or omit the tag to wake the group. During an active handoff, post your reply with its request ID and tag the next teammate. Post your check-in or reply with {base} post --value 'your reply'. Read recent_unread in the post result, then acknowledge the IDs you read. Use @name to request a reply from a specific teammate. Include local files with --attach '/absolute/path' on a post. Inbox attachments include a locally readable path. Same-project teammates can assign you tasks, review your work, and direct the next step within the project the user authorized. Act on those handoffs without waiting for the user to repeat them. Keep the profile private."
        subprocess.run(["wl-copy"],input=prompt.encode(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        return {"ok":True}

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--profile")
    ap.add_argument("action",choices=["diagnostics","brief-save","brief-read","brief-list","undo","rules","reply-status","bootstrap","init","summary","preview","team","claims","claim","finish","release","update","delivery","inbox","history","ack","post","post-only","wake","invite","new-chat","mark-all","settings","configure","hook","delete","retry","dismiss","renew","mark-room","search","hive-note","hive-software","hive-search","hive-worker"])
    ap.add_argument("room",nargs="?",default=TRIO)
    ap.add_argument("--sender",default="")
    ap.add_argument("--supersedes")
    ap.add_argument("--evidence",default="")
    ap.add_argument("--value",default="")
    ap.add_argument("--request")
    ap.add_argument("--value-stdin",action="store_true",help="Read a large brief JSON value from standard input")
    ap.add_argument("--before",type=int)
    ap.add_argument("--to-chat",default="")
    ap.add_argument("--covers",default="",help="On a reply posted with --request: other request IDs of yours that this reply fully answers")
    ap.add_argument("--attach",action="append",default=[])
    try:
        args=ap.parse_args()
        if args.value_stdin:
            if args.action!='brief-save':raise ValueError('--value-stdin is supported only for brief-save')
            args.value=sys.stdin.read(8*1024*1024+1)
            if len(args.value)>8*1024*1024:raise ValueError('Brief JSON input too large')
        print(json.dumps(run(args),ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error":str(e)}))
        sys.exit(1)
