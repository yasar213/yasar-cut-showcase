"""Local highlight detection and real FFmpeg exports. No paid services."""
import json
import math
import re
import subprocess
import wave
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import numpy as np


def youtube_url(value):
    p = urlparse(value.strip())
    host = (p.hostname or '').lower()
    if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443):
        raise ValueError('Use an HTTPS YouTube video link.')
    if host == 'youtu.be':
        video = p.path.strip('/')
    elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
        video = parse_qs(p.query).get('v', [''])[0] if p.path == '/watch' else (p.path.split('/')[2] if p.path.startswith(('/live/', '/shorts/')) else '')
    else:
        raise ValueError('Only YouTube video links are accepted.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video):
        raise ValueError('That link does not contain a valid YouTube video ID.')
    return 'https://www.youtube.com/watch?v=' + video


def run(args):
    result = subprocess.run(args, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace')[-1800:])
    return result.stdout


def probe(path):
    info = json.loads(run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)]))
    if not any(s.get('codec_type') == 'video' for s in info['streams']):
        raise ValueError('Please choose a video file containing a video track.')
    duration = float(info['format']['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('This file has no finite duration. Use a finished recording.')
    return duration


def download(url, folder, update):
    import yt_dlp
    def hook(data):
        if data['status'] == 'downloading':
            total = data.get('total_bytes') or data.get('total_bytes_estimate')
            pct = round(100 * data.get('downloaded_bytes', 0) / total) if total else None
            update('downloading', 'Downloading recording' + (f' · {pct}%' if pct is not None else '…'))
    opts = {'format': 'bv*[height<=720]+ba/b[height<=720]/b', 'outtmpl': str(folder / 'source.%(ext)s'),
            'merge_output_format': 'mp4', 'noplaylist': True, 'quiet': True,
            'progress_hooks': [hook], 'socket_timeout': 30, 'retries': 3}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info.get('is_live') or info.get('live_status') == 'is_upcoming':
            raise ValueError('Use a completed stream recording, not a live or upcoming stream.')
        if info.get('_type') == 'playlist':
            raise ValueError('Use one video, not a playlist.')
        ydl.download([url])
    files = [p for p in folder.glob('source.*') if p.suffix in ('.mp4', '.mkv', '.webm', '.mov')]
    if not files:
        raise RuntimeError('YouTube download did not produce a video. Try uploading the recording.')
    source = max(files, key=lambda p: p.stat().st_size)
    return source, info.get('title', 'YouTube recording'), info.get('heatmap') or []


def extract_audio(source, folder):
    path = folder / 'audio.wav'
    run(['ffmpeg', '-y', '-v', 'error', '-i', str(source), '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(path)])
    return path


def audio_energy(path):
    # Read in one-second chunks; a multi-hour stream never becomes one giant array.
    values = []
    with wave.open(str(path), 'rb') as f:
        while chunk := f.readframes(f.getframerate()):
            samples = np.frombuffer(chunk, dtype='<i2').astype(np.float32) / 32768
            values.append(float(np.sqrt(np.mean(samples * samples))))
    return np.asarray(values, dtype=float)


def transcribe(path, model_size, language, update, glossary=""):
    from faster_whisper import WhisperModel
    update('transcribing', 'Loading speech model (first run downloads it)…')
    model = WhisperModel(model_size, device='cpu', compute_type='int8')
    segments, info = model.transcribe(str(path), language=None if language in ('auto', 'mixed') else language,
                                     vad_filter=True, beam_size=5, task='transcribe', word_timestamps=True,
                                     multilingual=language == 'mixed', initial_prompt=glossary or None,
                                     condition_on_previous_text=False)
    result = []
    for s in segments:
        result.append({'start': s.start, 'end': s.end, 'text': s.text.strip(),
                       'words': [{'start': w.start, 'end': w.end, 'word': w.word.strip(),
                                  'probability': w.probability} for w in (s.words or [])]})
        update('transcribing', f'Transcribing · {int(s.end // 60)} minutes processed')
    return result, info.language


def normalize(values):
    values = np.asarray(values, dtype=float)
    if not len(values) or np.max(values) - np.min(values) < 1e-9:
        return np.zeros_like(values)
    return (values - np.min(values)) / (np.max(values) - np.min(values))


def scene_changes(source):
    """Structural scene cuts, not semantic visual understanding."""
    result=subprocess.run(['ffmpeg','-hide_banner','-i',str(source),'-an','-vf',
        "fps=1,scale=160:-2,select='gt(scene,0.18)',showinfo",'-f','null','-'],capture_output=True)
    if result.returncode: raise RuntimeError('Visual scene analysis failed.')
    return [float(t) for t in re.findall(r'pts_time:([0-9.]+)',result.stderr.decode(errors='replace'))]


def rank(energy, segments, heatmap, duration, length=45, count=5, min_score=0, scenes=None, allow_overlap=False):
    from bisect import bisect_left, bisect_right
    length=min(length,duration)
    last_start=max(0,duration-length)
    starts=list(np.arange(0,last_start+.001,max(2,length/5)))
    if not starts or abs(starts[-1]-last_start)>.01: starts.append(last_start)
    segments=sorted(segments,key=lambda s:s['start'])
    seg_starts=[s['start'] for s in segments]
    # A prefix maximum also handles occasional overlapping ASR segments.
    seg_ends=[]; maximum=0
    for seg in segments: maximum=max(maximum,seg['end']);seg_ends.append(maximum)
    scenes=sorted(scenes or [])
    raw=[]
    hooks=('why','secret','mistake','never','imagine','finally','actually','wait','wow',
           'unbelievable','how to','best','worst','எப்படி','ஏன்','முக்கிய','தவறு','பாருங்க')
    for start in starts:
        end=start+length
        left=bisect_right(seg_ends,start);right=bisect_left(seg_starts,end)
        excerpt=segments[left:right]
        text=' '.join(s['text'] for s in excerpt)
        audio=energy[int(start):max(int(start)+1,math.ceil(end))]
        peak=float(.6*np.mean(audio)+.4*np.percentile(audio,85)) if len(audio) else 0
        speech=min(len(text.split())/max(length*1.7,1),1)
        hook=sum(h in text.lower() for h in hooks)+min(text.count('?')+text.count('!'),3)*.3
        replay=[float(h.get('value',0)) for h in heatmap if float(h.get('end_time',0))>start and float(h.get('start_time',duration))<end]
        visual=bisect_left(scenes,end)-bisect_left(scenes,start)
        raw.append({'start':round(float(start),2),'end':round(float(end),2),'text':text,
                    'a':peak,'s':speech,'h':hook,'r':max(replay,default=0),'v':visual})
    normalized={k:normalize([x[k] for x in raw]) for k in ('a','s','h','r','v')}
    weights={'a':.30,'s':.15,'h':.25,'r':.30,'v':.15}
    active=[k for k in weights if any(normalized[k])]
    total=sum(weights[k] for k in active) or 1
    scores=sum((weights[k]*normalized[k] for k in active),np.zeros(len(raw)))/total
    chosen=[]
    for i in sorted(range(len(raw)),key=lambda i:float(scores[i]),reverse=True):
        x=raw[i]
        if float(scores[i])*100+1e-6<min_score: continue
        if not allow_overlap and any(min(x['end'],y['end'])-max(x['start'],y['start'])>0 for y in chosen): continue
        reasons=[]
        if x['r']>0: reasons.append('Viewer replay signal')
        if x['a']>0 and normalized['a'][i]>=.6: reasons.append('Audio energy peak')
        if x['h']>0: reasons.append('Speech hook / reaction')
        if x['v']>0 and normalized['v'][i]>=.6: reasons.append('Visual scene changes')
        if not reasons: reasons.append('Exploratory pick · weak signals')
        chosen.append({'id':len(chosen),'start':x['start'],'end':x['end'],'text':x['text'],
            'title':x['text'][:78] or f"Highlight at {int(x['start']//60):02}:{int(x['start']%60):02}",
            'signal_score':round(float(scores[i])*100),'reasons':reasons})
        if count>0 and len(chosen)>=count: break
    return chosen


def srt_time(seconds):
    ms = max(0, round(seconds*1000))
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'


def export_clip(source, output, start, end, vertical, segments, caption_project=None, fonts_dir=None):
    duration = probe(source)
    if not all(math.isfinite(v) for v in (start, end)) or not 0 <= start < end <= duration + .05 or end-start > 180:
        raise ValueError('Clip must be within the video and no longer than 180 seconds.')
    args = ['ffmpeg', '-y', '-v', 'error', '-ss', str(start), '-i', str(source), '-t', str(end-start)]
    overlay = ''
    if caption_project is not None:
        from captions import make_ass
        if vertical: width, height = 720, 1280
        else:
            info = json.loads(run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(source)]))
            width, height = [int(info['streams'][0][k])//2*2 for k in ('width','height')]
        ass_path = make_ass(caption_project, output.with_suffix('.ass'), width, height)
        # Use relative, generated filenames and a subprocess cwd: Windows drive colons never enter filter syntax.
        overlay = 'ass=filename=' + ass_path.name
        if fonts_dir: overlay += ':fontsdir=fonts'
    if vertical:
        # Full frame over a blurred background: no faces get cut off by a fixed crop.
        graph = '[0:v]split=2[bg][fg];[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=20:2[back];[fg]scale=720:1280:force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1[v]'
        if overlay: graph += ';[v]' + overlay + '[captioned]'
        args += ['-filter_complex', graph, '-map', '[captioned]' if overlay else '[v]', '-map', '0:a?']
    else:
        args += ['-map', '0:v:0', '-map', '0:a?', '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1' + (','+overlay if overlay else '')]
    command = args + ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-movflags', '+faststart', str(output)]
    result = subprocess.run(command, capture_output=True, cwd=output.parent)
    if result.returncode: raise RuntimeError(result.stderr.decode(errors='replace')[-1800:])
    if caption_project is not None:
        from captions import make_srt
        output.with_suffix('.srt').write_text(make_srt(caption_project), encoding='utf-8')
        return
    lines = []
    for s in segments:
        if s['end'] > start and s['start'] < end:
            lines += [str(len(lines)//4+1), f"{srt_time(max(0,s['start']-start))} --> {srt_time(min(end-start,s['end']-start))}", s['text'], '']
    if lines: output.with_suffix('.srt').write_text('\n'.join(lines), encoding='utf-8')
