"""Small optional adapter invoked after Common Room authenticates a chat."""
import json
import sqlite3
import sys
import time
import uuid
import hivedot
import wake_brief

def handle(request):
    if request['action']=='worker':
        import workers
        return workers.run(hivedot.STATE, request['room'], request['name'], request['job'], media=request.get('media'))
    if request['action']=='software':
        with sqlite3.connect((hivedot.STATE/'hive.db').as_uri()+'?mode=ro',uri=True,timeout=.2) as db:
            return hivedot.software.matches(db,request['query'],limit=5)
    sources=hivedot.sources()
    source=next((s for s in sources if s.get('wake_briefs') and s.get('room')==request['room']),None)
    if not source:
        return None
    with sqlite3.connect((hivedot.STATE/'hive.db').as_uri()+'?mode=rw',uri=True,timeout=.2) as db:
        db.executescript(wake_brief.SCHEMA)
        room,person=request['room'],request['person']
        if request['action']=='brief':
            return wake_brief.brief(db,room,person,request['mid'],source['project'],request['body'],source.get('brief_items',3))
        if request['action']=='search':
            # An assistant searches the knowledge of its own project only.
            exact,partial=hivedot.find(db,str(request.get('query',''))[:500],limit=8,only=source['project'])
            return [dict(ref=r[1],excerpt=r[3],cached=bool(r[2]),match='all words' if i<len(exact) else 'some words') for i,r in enumerate(exact+partial)]
        if request['action']=='ack':
            wake_brief.acknowledge(db,room,person,request['ids'])
        if request['action']=='note':
            text=request['text'].strip()
            if not text or len(text)>4000:
                raise ValueError('Use 1–4000 characters and include supporting evidence')
            return hivedot.add_note(db,source['project'],f'{person} (room {room})',text,request.get('evidence',''),request.get('supersedes'))

if __name__=='__main__':
    print(json.dumps(handle(json.load(sys.stdin))))
