"""Owner identity, with read-only compatibility for pre-bootstrap boards."""
def owner(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='board_identity'").fetchone():
        row=db.execute("SELECT person,name FROM board_identity WHERE singleton=1").fetchone()
        if row:return tuple(row)
    # Historical identifier is retained only for existing installations.
    try:
        from legacy_local import OWNER
        return OWNER
    except ImportError:
        # Packaged migration reads the stored human identity, never a personal default.
        rows=db.execute("SELECT DISTINCT id,name FROM members WHERE active=1 AND secret IS NULL AND id NOT LIKE 'room-ai-%' AND id NOT LIKE 'chat-%'").fetchall()
        if len(rows)==1:return tuple(rows[0])
        if not rows:return ('owner','You')
        raise ValueError('Owner identity needs migration; existing board is preserved')

def owner_id(db):
    return owner(db)[0]
