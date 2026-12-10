import importlib.util, pathlib, unittest, array, os, sys, wave, subprocess
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('hive_voice',pathlib.Path(__file__).resolve().parents[1]/'voice.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
class Voice(unittest.TestCase):
    def frames(self,detector,value,count):
        result=None
        for _ in range(count):result=detector.feed(array.array('h',[value]*1600).tobytes())
        return result
    def test_speech_then_pause_finishes(self):
        d=v.PauseDetector(2);self.frames(d,2500,5)
        self.assertIsNone(self.frames(d,0,19));self.assertEqual(self.frames(d,0,2),'finished')
    def test_resuming_speech_resets_countdown(self):
        d=v.PauseDetector(2);self.frames(d,2500,5);self.frames(d,0,15);self.frames(d,2500,3)
        self.assertIsNone(self.frames(d,0,15));self.assertEqual(self.frames(d,0,6),'finished')
    def test_initial_silence_and_click_are_not_speech(self):
        d=v.PauseDetector(2);self.frames(d,2500,1)
        self.assertIsNone(self.frames(d,0,85));self.assertEqual(self.frames(d,0,16),'empty')
    def test_never_keeps_recording(self):
        d=v.PauseDetector(0);self.frames(d,2500,5);self.assertIsNone(self.frames(d,0,110))
    def test_background_noise_does_not_trigger_speech(self):
        d=v.PauseDetector(2);self.assertEqual(self.frames(d,100,101),'empty');self.assertFalse(d.heard)
    def test_capture_pipeline_auto_finishes_and_removes_file(self):
        real_popen=subprocess.Popen
        reader,writer=os.pipe();paths=[]
        def capture(*args,**kwargs):
            # A stand-in audio source emits half a second of speech-level PCM and three seconds quiet.
            return real_popen([sys.executable,'-c',"import sys,array;sys.stdout.buffer.write(array.array('h',[2500]*8000+[0]*48000).tobytes())"],**kwargs)
        def sw(*args):
            if args[0]=='status':return {'phase':'idle'}
            paths.append(pathlib.Path(args[1]))
            with wave.open(str(paths[-1])) as wav:self.assertTrue(2.4<=wav.getnframes()/16000<=2.7)
            return {'ok':True,'session_id':12}
        try:
            with os.fdopen(reader,'r') as incoming,patch.object(v.sys,'stdin',incoming),patch.object(v.subprocess,'Popen',side_effect=capture),patch.object(v,'sw',side_effect=sw),patch.object(v,'transcript',return_value='hello'),patch.object(v,'event') as events:
                v.listen(2)
                self.assertIn(unittest.mock.call(text='hello'),events.call_args_list)
            self.assertFalse(paths[0].exists())
        finally:os.close(writer)
    def test_only_own_transcript_is_returned(self):
        with patch.object(v,'sw',return_value={'session_id':8,'last':{'session_id':8,'text':'mine'}}):self.assertEqual(v.transcript(8),'mine')
    def test_replaced_session_never_returns_someone_elses_words(self):
        with patch.object(v,'sw',return_value={'session_id':9,'last':{'session_id':9,'text':'other'}}):
            with self.assertRaisesRegex(ValueError,'replaced'):v.transcript(8)
    def test_busy_dictation_is_not_interrupted(self):
        with patch.object(v,'sw',return_value={'phase':'recording'}),patch.object(v.subprocess,'Popen') as process:
            with self.assertRaisesRegex(ValueError,'busy'):v.listen()
            process.assert_not_called()
    def test_timeout_is_bounded(self):
        with self.assertRaisesRegex(ValueError,'timed out'):v.transcript(8,timeout=0)
    def test_empty_speech_does_not_call_a_service(self):
        with patch.object(v.urllib.request,'build_opener') as opener:
            with self.assertRaises(ValueError):v.speak(' ')
            opener.assert_not_called()
    def test_a_missing_tool_or_service_is_explained_in_plain_words(self):
        missing=FileNotFoundError(2,'No such file or directory');missing.filename='superwhisper'
        self.assertEqual(v.plain(missing),v.MISSING['superwhisper'])
        self.assertNotIn('Errno',v.plain(OSError(5,'Input/output error')))
        self.assertEqual(v.plain(ValueError('Superwhisper is busy.')),'Superwhisper is busy.')
        class Refused:
            def open(self,*a,**k):raise ConnectionRefusedError(111,'Connection refused')
        with patch.object(v.urllib.request,'build_opener',return_value=Refused()),patch.object(v,'event'):
            with self.assertRaisesRegex(ValueError,'local voice service'):v.speak('hello')
if __name__=='__main__':unittest.main()
