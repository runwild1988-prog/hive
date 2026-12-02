import importlib.util,sys,tempfile,unittest,json,sqlite3
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));import bridge   # puts the knowledge engine's folder on the import path
spec=importlib.util.spec_from_file_location('portable_worker_under_test',ROOT/'portable/workers.py');worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
class PortableWorkers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.files=self.root/'files';self.files.mkdir()
        self.cfg=dict(kind='file-inventory',enabled=True,rooms=['demo'],root=str(self.files),max_files=10)
        self.mock=patch.object(worker.worker_settings,'load',return_value=self.cfg);self.mock.start()
    def tearDown(self):self.mock.stop();self.tmp.cleanup()
    def run_job(self,key='one',room='demo'):return worker.run(self.root,room,'Inventory',key)
    def test_bounded_inventory_and_no_repeat(self):
        (self.files/'a.py').write_text('secret content');(self.files/'b.txt').write_text('test')
        (self.files/'.hidden').write_text('hidden');(self.files/'outside').symlink_to('/etc/passwd')
        result=self.run_job();self.assertEqual(result['files'],2);self.assertNotIn('secret content',json.dumps(result))
        (self.files/'new.py').write_text('new');self.assertEqual(self.run_job(),result)
    def test_cross_room_and_disabled_are_rejected(self):
        with self.assertRaises(ValueError):self.run_job(room='elsewhere')
        self.cfg['enabled']=False
        with self.assertRaises(ValueError):self.run_job()
    def test_caps_report_incomplete(self):
        self.cfg['max_files']=1
        for name in ('a.py','b.py'):(self.files/name).touch()
        result=self.run_job();self.assertEqual(result['files'],1);self.assertTrue(result['truncated'])
    def test_changed_configuration_cannot_reuse_id(self):
        self.run_job();self.cfg['max_files']=5
        with self.assertRaisesRegex(ValueError,'different worker configuration'):self.run_job()
    def test_inflight_request_is_not_run_twice(self):
        self.run_job()
        d=sqlite3.connect(self.root/'hive.db')
        try:
            d.execute('DELETE FROM worker_results');d.commit()
        finally:d.close()
        with self.assertRaisesRegex(ValueError,'already running'):self.run_job()
