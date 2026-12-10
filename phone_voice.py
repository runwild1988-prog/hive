"""Bounded phone audio transcription. Caller must authenticate and validate Origin first.

No microphone access on the PC, no board write, no clipboard insertion. The phone supplies audio.
Superwhisper's configured provider and retention policy apply, as with desktop dictation.
"""
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import wave
import voice

MAX_BYTES=8*1024*1024
MAX_SECONDS=120
FORMATS={'audio/mp4':'mov','video/mp4':'mov','audio/x-m4a':'mov',
         'audio/webm':'matroska','video/webm':'matroska','audio/ogg':'ogg',
         'application/ogg':'ogg','audio/wav':'wav','audio/x-wav':'wav'}
_gate=threading.Lock()


def transcribe(device_id,audio,mime):
    """Return text or raise ValueError; concurrent phone dictations fail promptly.

    device_id is the authenticated phone ID, never a caller-selected filesystem path.
    mime may include codecs. Media is decoded to bounded mono PCM before sending to the installed transcriber.
    """
    if not isinstance(device_id,str) or not device_id:raise ValueError('Pair this phone first.')
    if not isinstance(audio,bytes) or not audio or len(audio)>MAX_BYTES:
        raise ValueError('Recording must be nonempty and no larger than 8 MB.')
    fmt=FORMATS.get(str(mime).split(';',1)[0].strip().lower())
    if not fmt:raise ValueError('Unsupported recording format. Use the microphone button or keyboard dictation.')
    if not _gate.acquire(blocking=False):raise ValueError('Another phone is transcribing. Please try again shortly.')
    try:
        runtime=os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()
        # Per-user cross-process lock avoids two phone-service instances using the shared transcriber at once.
        lockpath=Path(runtime)/('hive-phone-voice-'+str(os.getuid())+'.lock')
        fd=os.open(lockpath,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('Phone dictation is busy. Please try again shortly.')
            if voice.sw('status').get('phase')!='idle':raise ValueError('Desktop dictation is busy. Finish it first.')
            with tempfile.TemporaryDirectory(prefix='hive-phone-voice-',dir=runtime) as folder:
                source=Path(folder)/'input';source.write_bytes(audio)
                target=Path(folder)/'speech.wav'
                try:
                    done=subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe',
                        '-f',fmt,'-i',str(source),'-map','0:a:0','-vn','-ac','1','-ar','16000',
                        '-t',str(MAX_SECONDS+1),'-c:a','pcm_s16le','-y',str(target)],
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=25)
                except subprocess.TimeoutExpired:raise ValueError('Audio conversion timed out. Try a shorter recording.')
                if done.returncode or not target.is_file():raise ValueError('The recording could not be decoded. Please record again.')
                with wave.open(str(target),'rb') as wav:
                    seconds=wav.getnframes()/wav.getframerate()
                if seconds<=0 or seconds>MAX_SECONDS:raise ValueError('Record between a moment and two minutes, then try again.')
                if voice.sw('status').get('phase')!='idle':raise ValueError('Desktop dictation became busy. Please try again shortly.')
                result=voice.sw('transcribe',str(target))
                if not result.get('ok') or 'session_id' not in result:raise ValueError('The transcriber did not accept this recording.')
                text=voice.transcript(result['session_id'])
                if not text.strip():raise ValueError('No speech detected. Try speaking closer to the phone.')
                return text
    except FileNotFoundError:raise ValueError('Phone voice needs FFmpeg and Superwhisper installed on the computer.')
    except subprocess.SubprocessError:raise ValueError('The transcription service did not respond. Please try again.')
    finally:_gate.release()
