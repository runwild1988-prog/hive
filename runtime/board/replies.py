#!/usr/bin/env python3
"""One bounded conversation at a time per room, independent across rooms."""
import concurrent.futures
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
import health
import logging
import awareness
import tasks
import groups
import attachments
import existing
import base64
from room import STATE,recent_unread,hive_request,rules

def connect():
    return health.connect(STATE/'room.db')

def answer(provider,prompt,images=()):
    exe=shutil.which(provider)
    if not exe: raise ValueError("Provider executable unavailable")
    with tempfile.TemporaryDirectory(prefix='common-room-turn-') as cwd:
        output=Path(cwd)/'answer'
        if provider=='codex':
            args=['exec','--ignore-user-config','--ignore-rules','--ephemeral','--skip-git-repo-check','--sandbox','read-only','-o',str(output),'-']
        elif provider=='claude':
            args=['-p','--tools','','--strict-mcp-config','--mcp-config','{"mcpServers":{}}','--setting-sources','','--no-session-persistence','--output-format','text']
        else:
            source=Path(cwd)/'prompt.txt'
            source.write_text(prompt)
            args=['--minimal','--no-subagents','--disable-web-search','--tools','','--max-turns','1','--prompt-file',str(source)]
        if images and provider in ('claude','codex'):
            parts=[]
            for i,path in enumerate(images):
                preview=Path(cwd)/f'image-{i}.jpg'
                decoder={'.jpg':'jpeg','.jpeg':'jpeg'}.get(path.suffix.lower(),path.suffix[1:].lower())
                with path.open('rb') as image_file:
                    subprocess.run(['magick','-limit','memory','128MiB','-limit','disk','256MiB',
                                    decoder+':-[0]','-auto-orient','-thumbnail','1200x1200>',
                                    '-background','white','-alpha','remove','-quality','80',str(preview)],
                                   stdin=image_file,stderr=subprocess.PIPE,check=True,timeout=20)
                if provider=='codex':
                    args[-1:-1]=['--image',str(preview)]
                else:
                    parts.append(dict(type='image',source=dict(type='base64',media_type='image/jpeg',
                                      data=base64.b64encode(preview.read_bytes()).decode('ascii'))))
            if parts:
                args[args.index('--output-format')+1]='stream-json'
                args+=['--input-format','stream-json','--verbose']
                prompt=json.dumps(dict(type='user',message=dict(role='user',content=[dict(type='text',text=prompt),*parts])))+'\n'
        with subprocess.Popen([exe,*args],cwd=cwd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True) as proc:
            try: stdout,stderr=proc.communicate(prompt if provider!='grok' else '',timeout=120)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL);proc.communicate()
                raise ValueError("Timed out after 120 seconds")
        if proc.returncode:
            diag=(stderr+' '+stdout).lower()
            if any(s in diag for s in ('login','log in','sign in','authenticat','api key','api_key','unauthorized','not logged')): raise ValueError("Provider sign-in required")
            if any(s in diag for s in ('rate limit','usage limit','quota')): raise ValueError("Provider usage limit")
            raise ValueError(f"Provider exited with code {proc.returncode}")
        if provider=='claude' and images and parts:
            events=[json.loads(line) for line in stdout.splitlines() if line.strip()]
            result_event=next(e for e in reversed(events) if e.get('type')=='result')
            if result_event.get('is_error'): raise ValueError("Claude could not process the attachment")
            stdout=result_event['result']
        result=(output.read_text() if provider=='codex' else stdout).strip()
        if not result or len(result)>20000: raise ValueError("Provider returned an empty or oversized reply")
        return result

def claim(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        job=db.execute("""SELECT t.rowid AS job,t.*,e.provider FROM turns t JOIN engines e ON e.room=t.room AND e.person=t.person
        WHERE state='queued' AND NOT EXISTS(SELECT 1 FROM turns s WHERE s.room=t.room AND s.person=t.person AND s.state='running')
        ORDER BY t.rowid LIMIT 1""").fetchone()
        if job: db.execute("UPDATE turns SET state='running' WHERE rowid=?",(job['job'],))
        return job

def turn(job):
    with closing(connect()) as db:
        try:
            # Only this room's group-visible messages. Keep the originating request in view.
            query="""SELECT m.id,p.name,m.body FROM messages m JOIN members p ON p.room=m.room AND p.id=m.sender
                     WHERE m.room=? AND m.recipient IS NULL"""
            reading=awareness.is_read(db,job['room'],job['root'],job['person'])
            if reading and db.execute("SELECT 1 FROM receipts WHERE room=? AND mid=? AND person=?",(job['room'],job['root'],job['person'])).fetchone():
                with db:db.execute("UPDATE turns SET state='read' WHERE room=? AND root=? AND step=? AND state='running'",(job['room'],job['root'],job['step']))
                return
            anchor=db.execute(query+" AND m.id=?",(job['room'],job['root'])).fetchone()
            previous=db.execute(query+" AND m.id<? ORDER BY m.id DESC LIMIT 5",(job['room'],job['root'])).fetchall()
            replies=db.execute(query+" AND m.request LIKE ? ORDER BY m.id DESC LIMIT 5",(job['room'],f"auto:{job['root']}:%")).fetchall()
            rows=list(previous[::-1])+([anchor] if anchor else [])+list(replies[::-1])
            prompt=("You are "+groups.PROVIDERS[job['provider']]+" participating in a Common Room group. "
                    "Answer the originating message and build on relevant peer replies. Text conversation only. "
                    "Follow task assignments and review feedback from teammates in this project. Carry out the requested work in your reply without waiting for the user to confirm routine handoffs. The user sets the project scope. Keep the reply concise. Originating message #"+str(job['root'])+".\n"+
                    json.dumps([dict(id=r[0],speaker=r[1],message=r[2][:4000]) for r in rows],ensure_ascii=False))
            prompt="Hive coordination rules:\n"+rules()["text"]+"\nProvider execution mode: you are a text-only helper. Do not claim to run board tools yourself; the runner posts your answer and receipts.\n"+prompt
            files,images=attachments.context(attachments.items(db,job['room'],job['root']))
            if files:
                prompt+="\nShared attachments on this request: "+json.dumps(files,ensure_ascii=False)
            prompt+="\nTeam activity: "+json.dumps(awareness.context(db,job['room']),ensure_ascii=False)
            if reading:prompt="Read-only room notification. Read this context and acknowledge privately with OK.\n"+prompt[prompt.index('\n'):]
            brief=hive_request('brief',job['room'],job['person'],mid=job['root'],body=anchor[2]) if anchor else None
            if brief:
                prompt+="\nHiveDot evidence: "+json.dumps(brief,ensure_ascii=False)
            result=answer(job['provider'],prompt,images)
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM turns WHERE rowid=? AND room=? AND root=? AND step=? AND state='running'",(job["job"],job["room"],job["root"],job["step"])).fetchone():return
                if reading:
                    db.executemany("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",((job['room'],r[0],job['person']) for r in rows))
                    db.execute("UPDATE turns SET state='read' WHERE rowid=?",(job['job'],))
                    if brief:hive_request('ack',job['room'],job['person'],ids=[job['root']])
                    return
                mid=db.execute("SELECT coalesce(max(id),0)+1 FROM messages WHERE room=?",(job['room'],)).fetchone()[0]
                db.execute("INSERT INTO messages VALUES(?,?,?,NULL,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'),?)",
                           (job['room'],mid,job['person'],result,f"auto:{job['root']}:{job['step']}"))
                thread=db.execute("SELECT root FROM post_threads WHERE room=? AND mid=?",(job['room'],job['root'])).fetchone()
                groups.schedule(db,job['room'],mid,job['person'],result,thread[0] if thread else job['root'])
                awareness.enqueue(db,job['room'],mid,job['person'],result)
                db.execute("UPDATE turns SET state='replied' WHERE rowid=?",(job['job'],))
                db.executemany("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",((job['room'],r[0],job['person']) for r in rows))
            if brief:hive_request('ack',job['room'],job['person'],ids=[job['root']])
            missed=recent_unread(db,job['room'],job['person'])
            if missed:
                try:
                    answer(job['provider'],"Catch up on these recent room messages. Read them and reply with OK only. "+
                           json.dumps([dict(id=m['id'],speaker=m['name'],text=m['body'][:4000]) for m in missed]))
                except Exception:
                    with db: db.execute("UPDATE turns SET detail='Reply posted; catch-up pending' WHERE room=? AND root=? AND step=?",(job['room'],job['root'],job['step']))
                else:
                    with db: db.executemany("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",[(job['room'],m['id'],job['person']) for m in missed])
        except Exception as exc:
            with db: db.execute("UPDATE turns SET state='failed',detail=? WHERE rowid=? AND room=? AND root=? AND step=?",(str(exc)[:180],job['job'],job['room'],job['root'],job['step']))
            # Skip later attempts from this provider on this specific request.
            with db: db.execute("UPDATE turns SET state='cancelled' WHERE room=? AND root=? AND person=? AND state='queued'",(job['room'],job['root'],job['person']))

def deliver_existing(job):
    with closing(connect()) as db:
        existing.dispatch(db,job,STATE)

def main():
    with closing(connect()) as db,concurrent.futures.ThreadPoolExecutor(3) as pool:
        groups.setup(db)
        attachments.setup(db)
        existing.setup(db)
        tasks.setup(db)
        awareness.setup(db)
        health.setup(db)
        with db: db.execute("UPDATE turns SET state='uncertain',detail='Interrupted before receipt' WHERE state='running'")
        active=set()
        next_alert=0
        while True:
            for future in list(active):
                if future.done():
                    active.remove(future)
                    try: future.result()
                    except Exception: logging.exception('Common Room worker failed; delivery retained for review')
            try:
                if time.time()>=next_alert:
                    next_alert=time.time()+60
                    health.alert_new(db)
                while len(active)<3:
                    native=existing.claim(db)
                    if native:
                        active.add(pool.submit(deliver_existing,native))
                        continue
                    job=claim(db)
                    if not job: break
                    active.add(pool.submit(turn,job))
            except sqlite3.OperationalError as exc:
                db.rollback()
                if not any(word in str(exc).lower() for word in ('locked','busy')): raise
                logging.warning('Common Room database busy; retrying dispatcher in 2 seconds')
                time.sleep(2)
            time.sleep(1)
if __name__=='__main__': main()
