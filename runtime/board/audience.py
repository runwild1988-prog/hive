"""Shared addressing rules for native chats and managed AI participants."""
import re

def recipients(body,members,sender,followup=False,strict=False):
    aliases={}
    for member in members:
        label=member['label']
        for name in {label,label.split(' · ')[0],*member.get('aliases',[])}:
            aliases.setdefault(name.casefold(),set()).add(member['person'])
    aliases["everyone"]={m["person"] for m in members}
    selected=set()
    pattern=r'(?<![\w@])@('+'|'.join(re.escape(n) for n in sorted(aliases,key=len,reverse=True))+r')(?![\w-])'
    def match_tag(match):
        people=aliases[match[1].casefold()]
        if match[1].casefold()=='everyone':
            selected.update(people)
        elif len(people)>1:
            if strict:raise ValueError('Ambiguous chat name: use the full name shown in the room')
        else:selected.update(people)
        return ' '
    rest=re.sub(pattern,match_tag,body,flags=re.I) if aliases else body
    tagged=rest!=body
    # The widget uses @name as an example in instructions that can be pasted into posts.
    remaining_tags=re.sub(r'(?<![\w@])@name(?![\w-])',' ',rest,flags=re.I)
    unknown=re.search(r'(?<![\w@])@[\w-]+',remaining_tags)
    if unknown:
        if strict:raise ValueError(f"Unknown chat {unknown[0]}. Choose a connected chat or use @everyone.")
        return []
    return [m for m in members if m['person']!=sender and
            (m['person'] in selected if tagged else not followup)]

def remember(db,room,mid,root):
    db.execute('INSERT INTO post_threads VALUES(?,?,?)',(room,mid,root))

def remaining(db,room,root,limit):
    # All initial recipients may reply. The configured budget bounds subsequent directed wakes.
    native=db.execute('SELECT count(*) FROM deliveries WHERE room=? AND root=? AND mid!=root',(room,root)).fetchone()[0]
    managed=db.execute("""SELECT count(*) FROM turns t JOIN post_threads p ON p.room=t.room AND p.mid=t.root
                          WHERE p.room=? AND p.root=? AND p.mid!=p.root""",(room,root)).fetchone()[0]
    return max(0,limit-native-managed)
