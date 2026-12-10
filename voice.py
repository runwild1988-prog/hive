#!/usr/bin/env python3
"""Optional desktop speech adapter. No board writes, auto-paste or model downloads."""
import json, os, select, signal, subprocess, sys, tempfile, time, urllib.request, array, math, wave

def event(**data):
    print(json.dumps(data), flush=True)

def sw(*args):
    return json.loads(subprocess.check_output(['superwhisper', *args], timeout=10))

def transcript(session, timeout=120):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        state=sw('status');last=state.get('last') or {}
        if last.get('session_id')==session:
            if last.get('error'):raise ValueError(str(last['error']))
            return str(last.get('text') or '')
        if state.get('session_id',session)>session:
            raise ValueError('Another dictation replaced this one. Please try again.')
        time.sleep(.3)
    raise ValueError('Transcription timed out. Your typed draft is unchanged.')

class PauseDetector:
    """Local volume estimate, not semantic end-of-turn recognition."""
    def __init__(self,pause=2):
        self.pause=pause;self.elapsed=0.;self.noise=.003;self.voiced=0.;self.heard=False;self.quiet=0.
    def feed(self,pcm):
        samples=array.array('h',pcm)
        if sys.byteorder!='little':samples.byteswap()
        if not samples:return None
        dt=len(samples)/16000;self.elapsed+=dt
        rms=math.sqrt(sum(x*x for x in samples)/len(samples))/32768
        threshold=max(.012,min(.08,self.noise*3))
        if rms>threshold:
            self.voiced+=dt;self.quiet=0.
            if self.voiced>=.2:self.heard=True
        else:
            self.voiced=0.;self.quiet+=dt
            self.noise=.98*self.noise+.02*rms
        if self.pause and self.heard and self.quiet>=self.pause:return 'finished'
        if self.pause and not self.heard and self.elapsed>=10:return 'empty'
        return None

def listen(pause=2):
    state=sw('status')
    if state.get('phase')!='idle':raise ValueError('Superwhisper is busy. Finish its current dictation first.')
    with tempfile.TemporaryDirectory(prefix='hive-voice-',dir=os.environ.get('XDG_RUNTIME_DIR')) as folder:
        path=folder+'/speech.wav'
        p=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-f','pulse','-i','default','-ac','1','-ar','16000','-t','120','-f','s16le','pipe:1'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            detector=PauseDetector(pause);end=time.monotonic()+125;last_notice=-1;carry=b'';received=False
            with wave.open(path,'wb') as wav:
                wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
                while time.monotonic()<end:
                    ready=select.select([sys.stdin,p.stdout],[],[],.1)[0]
                    if sys.stdin in ready:
                        sys.stdin.readline();break
                    if p.stdout in ready:
                        data=os.read(p.stdout.fileno(),3200)
                        if not data:break
                        carry+=data
                        while len(carry)>=3200:
                            chunk,carry=carry[:3200],carry[3200:];wav.writeframesraw(chunk)
                            if not received:event(state='recording');received=True
                            decision=detector.feed(chunk)
                            if int(detector.elapsed*4)!=last_notice:
                                last_notice=int(detector.elapsed*4)
                                event(seconds=round(detector.elapsed,1),remaining=round(max(0,pause-detector.quiet),1) if pause and detector.heard else -1)
                            if decision=='empty':raise ValueError('No speech detected in ten seconds. Tap the microphone to try again.')
                            if decision=='finished':break
                        else:continue
                        if decision=='finished':break
                    elif p.poll() is not None:break
                if carry:wav.writeframesraw(carry[:len(carry)//2*2])
            if not received:raise ValueError('Could not capture audio from the default microphone.')
            if p.poll() is None:p.terminate();p.wait(timeout=5)
            if sw('status').get('phase')!='idle':raise ValueError('Superwhisper became busy. Please try again.')
            event(state='transcribing')
            answer=sw('transcribe',path)  # never inserts into another application
            if not answer.get('ok') or 'session_id' not in answer:raise ValueError('Superwhisper did not accept the recording.')
            text=transcript(answer['session_id'])
            if not text.strip():raise ValueError('No speech was detected. Try speaking closer to the microphone.')
            event(text=text)
        finally:
            if p.poll() is None:p.kill();p.wait()
            p.stdout.close()

def speak(text):
    if not text.strip():raise ValueError('There is no text to read.')
    event(state='preparing')
    # Existing local Kokoro voice. Optional: Hive remains functional when the service is absent.
    request=urllib.request.Request('http://127.0.0.1:47900/tts',data=json.dumps({'text':text[:6000],'voice':'af_heart'}).encode(),headers={'Content-Type':'application/json'},method='POST')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request,timeout=60) as response:
            audio=response.read(32*1024*1024+1)
    except OSError:raise ValueError('Read aloud needs a local voice service, and none answered on this computer.')
    if not audio or len(audio)>32*1024*1024 or not audio.startswith(b'RIFF'):raise ValueError('The local voice service did not return playable audio.')
    event(state='speaking')
    p=subprocess.Popen(['ffplay','-nodisp','-autoexit','-loglevel','error','-i','pipe:0'],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        p.communicate(audio,timeout=300)
        if p.returncode:raise ValueError('Audio playback failed.')
    finally:
        if p.poll() is None:p.kill();p.wait()

MISSING={'superwhisper':'Dictation needs Superwhisper, which is not installed on this computer.',
         'ffmpeg':'Dictation needs FFmpeg, which is not installed on this computer.',
         'ffplay':'Read aloud needs FFplay (part of FFmpeg), which is not installed on this computer.'}

def plain(exc):
    """What the person is shown: never a raw system error."""
    if isinstance(exc,FileNotFoundError):return MISSING.get(os.path.basename(str(exc.filename or '')),'A voice tool is missing on this computer.')
    if isinstance(exc,ValueError):return str(exc)
    return 'Voice stopped because of a problem on this computer. Your draft is unchanged.'

def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    try:
        if len(sys.argv)>=2 and sys.argv[1]=='listen':
            pause=float(sys.argv[2]) if len(sys.argv)>2 else 2
            if pause not in (0,1,2,3,5):raise ValueError('Choose a pause of 1, 2, 3 or 5 seconds, or Never.')
            listen(pause)
        elif sys.argv[1:] == ['speak']:speak(sys.stdin.read(24001))
        else:raise ValueError('Unknown voice action')
    except Exception as exc:event(error=plain(exc))
    finally:event(state='idle')
if __name__=='__main__':main()
