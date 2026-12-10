import io,sys,tempfile,unittest,wave,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import phone_voice as pv

def sample(seconds=.1):
    out=io.BytesIO()
    with wave.open(out,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\x00\x00'*int(16000*seconds))
    return out.getvalue()

class PhoneVoice(unittest.TestCase):
    def test_validation_before_any_service_call(self):
        with patch.object(pv.voice,'sw') as sw:
            for device,data,mime in [('',sample(),'audio/wav'),('phone',b'','audio/wav'),('phone',b'x'*(pv.MAX_BYTES+1),'audio/wav'),('phone',sample(),'text/plain')]:
                with self.assertRaises(ValueError):pv.transcribe(device,data,mime)
            sw.assert_not_called()
    def test_busy_phone_rejected_without_wait(self):
        pv._gate.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'Another phone'):pv.transcribe('phone',sample(),'audio/wav')
        finally:pv._gate.release()
    def test_busy_desktop_not_interrupted(self):
        with patch.object(pv.voice,'sw',return_value={'phase':'recording'}):
            with self.assertRaisesRegex(ValueError,'Desktop dictation'):pv.transcribe('phone',sample(),'audio/wav')
    def test_real_decode_own_session_and_cleanup(self):
        paths=[]
        def sw(*args):
            if args[0]=='status':return {'phase':'idle'}
            self.assertEqual(args[0],'transcribe');paths.append(Path(args[1]));self.assertTrue(paths[-1].exists());return {'ok':True,'session_id':123}
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'XDG_RUNTIME_DIR':folder}),patch.object(pv.voice,'sw',side_effect=sw),patch.object(pv.voice,'transcript',return_value='Phone words') as transcript:
            self.assertEqual(pv.transcribe('phone',sample(),'audio/wav; codecs=pcm'),'Phone words');transcript.assert_called_once_with(123)
            self.assertFalse(paths[0].exists());self.assertEqual(list(Path(folder).glob('hive-phone-voice-*/*')),[])
    def test_bad_audio_never_reaches_transcriber(self):
        with patch.object(pv.voice,'sw',return_value={'phase':'idle'}) as sw:
            with self.assertRaisesRegex(ValueError,'decoded'):pv.transcribe('phone',b'not audio','audio/mp4')
            self.assertEqual(sw.call_count,1)
    def test_long_audio_is_rejected_not_silently_truncated(self):
        with patch.object(pv.voice,'sw',return_value={'phase':'idle'}) as sw:
            with self.assertRaisesRegex(ValueError,'two minutes'):pv.transcribe('phone',sample(120.5),'audio/wav')
            self.assertEqual(sw.call_count,1)
    def test_transcription_failure_cleans_up(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'XDG_RUNTIME_DIR':folder}),patch.object(pv.voice,'sw',side_effect=[{'phase':'idle'},{'phase':'idle'},{'ok':True,'session_id':9}]),patch.object(pv.voice,'transcript',side_effect=ValueError('replaced')):
            with self.assertRaisesRegex(ValueError,'replaced'):pv.transcribe('phone',sample(),'audio/wav')
            self.assertEqual(list(Path(folder).glob('hive-phone-voice-*/*')),[])
if __name__=='__main__':unittest.main()
