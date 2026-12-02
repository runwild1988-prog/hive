"""Bounded, deterministic handoff briefs for opted-in Common Room groups."""
import re

SCHEMA = """
CREATE TABLE IF NOT EXISTS offered(room TEXT,person TEXT,mid INTEGER,doc INTEGER,stamp TEXT,PRIMARY KEY(room,person,mid,doc));
CREATE TABLE IF NOT EXISTS seen(room TEXT,person TEXT,doc INTEGER,stamp TEXT,PRIMARY KEY(room,person,doc,stamp));
"""

def brief(db,room,person,mid,project,body,limit=3):
    terms=[t for t in re.findall(r'\w+',body.lower()) if len(t)>3 and t not in
           {'please','from','that','this','with','have','what','your','would','common','room','using','create','make','need','could','install','download'}][:16]
    if not terms:
        return []
    terms=['"'+term+'"' for term in dict.fromkeys(terms)]
    query=' OR '.join(terms)
    # Outside the group's own project a word found all over the index ("system", "building")
    # says nothing about the request, so only the less common words may pull other sources in.
    common=max(25,db.execute('SELECT count(*) FROM docs').fetchone()[0]*3//100)
    rare=[t for t in terms if db.execute('SELECT count(*) FROM search WHERE search MATCH ?',(t,)).fetchone()[0]<=common]
    if len(rare)>1:
        # One stray word ("faster") in a long description is also noise: ask for the word in the record's name, or two of them together.
        rare='(ref : ('+' OR '.join(rare)+')) OR '+' OR '.join(f'({a} AND {b})' for i,a in enumerate(rare) for b in rare[i+1:])
    else:
        rare=' OR '.join(rare)
    rows=db.execute("""SELECT docs.id,docs.ref,docs.stamp,snippet(search,1,'','','…',18),health.error
        FROM search JOIN docs ON docs.id=search.rowid LEFT JOIN health ON health.source=docs.source
        WHERE search MATCH ? AND (project=? OR (docs.source LIKE '% capability' OR docs.source='Installed software'
        OR docs.source LIKE 'Host tools · %' OR docs.source LIKE 'Host projects · %'
        OR docs.source LIKE 'Projects · %' OR docs.source LIKE 'Share · %' OR docs.source LIKE 'Drive · %')
        AND docs.id IN (SELECT rowid FROM search WHERE search MATCH ?))
        AND NOT EXISTS(SELECT 1 FROM note_revisions WHERE old_ref=docs.ref) AND docs.ref!=? AND NOT EXISTS(SELECT 1 FROM seen WHERE room=? AND person=? AND doc=docs.id AND seen.stamp=docs.stamp)
        ORDER BY bm25(search),docs.id DESC LIMIT ?""",(query,project,rare or '""',f'{project} #{mid}',room,person,min(8,max(1,int(limit))))).fetchall()
    with db:
        db.executemany('INSERT OR REPLACE INTO offered VALUES(?,?,?,?,?)',[(room,person,mid,i,s) for i,_,s,_,_ in rows])
    return [dict(source=ref[:240],excerpt=excerpt[:240],cached=bool(error)) for _,ref,_,excerpt,error in rows]

def acknowledge(db,room,person,ids):
    with db:
        for mid in ids:
            db.execute('INSERT OR IGNORE INTO seen SELECT room,person,doc,stamp FROM offered WHERE room=? AND person=? AND mid=?',(room,person,mid))
            db.execute('DELETE FROM offered WHERE room=? AND person=? AND mid=?',(room,person,mid))
