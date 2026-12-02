"""Allowlisted support counters: no message contents, identities, paths or secrets."""
import sqlite3
STATES=('queued','sending','waiting','replied','read','unconfirmed','expired','uncertain','failed','cancelled','dismissed','running')
def report(db):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    result={'format':'hive-board-diagnostics-v1','counts':{},'delivery_states':{},'helper_states':{}}
    for table in ('rooms','members','messages','receipts','task_claims','project_briefs'):
        if table in tables:result['counts'][table]=db.execute('SELECT count(*) FROM '+table).fetchone()[0]
    for table,key in [('deliveries','delivery_states'),('turns','helper_states')]:
        if table in tables:
            counts=dict(db.execute('SELECT state,count(*) FROM '+table+' GROUP BY state'))
            result[key]={state:counts[state] for state in STATES if state in counts}
            result[key]['other']=sum(n for state,n in counts.items() if state not in STATES)
    result['journal_mode']=db.execute('PRAGMA journal_mode').fetchone()[0]
    # Don't echo raw integrity error text, which may contain application values.
    result['database_check']='ok' if db.execute('PRAGMA quick_check').fetchone()[0]=='ok' else 'needs-review'
    return result
