"""A small temporary board for Hive's tests: one project, its owner, two assistants and one connected chat."""
import json,sqlite3,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
import bridge   # puts the board engine's folder on the import path
import room,groups,existing,tasks,awareness,health,attachments

class Board:
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)
        self.db=sqlite3.connect(self.path/'room.db');self.db.row_factory=sqlite3.Row
        self.db.executescript(room.SCHEMA)
        for part in (groups,existing,tasks,awareness,health,attachments):part.setup(self.db)
        # As a new install records its owner, so these tests do not depend on the PC they run on.
        self.db.execute('CREATE TABLE board_identity(singleton INTEGER PRIMARY KEY CHECK(singleton=1),person TEXT NOT NULL,name TEXT NOT NULL)')
        self.db.execute("INSERT INTO board_identity VALUES(1,'owner','Owner')")
        self.db.execute("INSERT INTO rooms VALUES('test','Test')")
        self.db.execute("INSERT INTO groupsettings VALUES('test',1,3)")
        self.db.executemany("INSERT INTO members VALUES('test',?,?,1,?)",[('owner','Owner',None),('a','Alice',room.digest('token')),('b','Bob',room.digest('bob'))])
        self.db.execute("INSERT INTO routes VALUES('test-route','codex','test-chat','Alice')")
        self.db.execute("INSERT INTO connections VALUES('test','a','test-route','profile.json')")
        (self.path/'profile.json').write_text(json.dumps(dict(room='test',person='a',token='token')))
        self.db.commit()
        self.state=patch.object(room,'STATE',self.path);self.state.start()
        self.hive=patch.object(room,'hive_request',return_value=None);self.hive.start()
    def tearDown(self):
        self.hive.stop();self.state.stop();self.db.close();self.temp.cleanup()
    def message(self,n,created='2026-11-01T00:00:00Z'):
        self.db.execute("INSERT INTO messages VALUES('test',?,'owner',NULL,?, ?, ?)",(n,f'task {n}',created,str(n)));self.db.commit()
    def job(self,state='unconfirmed',started=None):
        """Alice has been woken for message 1."""
        self.message(1)
        self.db.execute("INSERT INTO deliveries VALUES('wake-test','test',1,1,'Alice','a','test-route',1,?,?,?)",(state,started if started is not None else time.time()-400,'overdue'));self.db.commit()
