import json
import os
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
import engine
import updater
import zipfile
from captions import Project, Style, group_words

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('STREAMCUT_DATA', str(ROOT / 'data'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='Yasar Cut')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])
app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')
POOL = ThreadPoolExecutor(max_workers=1)
LOCK = threading.RLock()
JOBS = {}
for meta in DATA.glob('*/job.json'):
    try:
        item = json.loads(meta.read_text(encoding='utf-8'))
        if item['status'] not in ('ready', 'error', 'cancelled'):
            item.update(status='error', message='Processing was interrupted. Please start a new project.')
        JOBS[item['id']] = item
    except (ValueError, KeyError): pass

@app.middleware('http')
async def same_origin(request: Request, call_next):
    origin = request.headers.get('origin')
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and origin and origin != str(request.base_url).rstrip('/'):
        return JSONResponse({'detail': 'Cross-origin requests are disabled.'}, status_code=403)
    return await call_next(request)

class Settings(BaseModel):
    length: int = Field(default=45, ge=5, le=180)
    count: int = Field(default=0, ge=0, le=10000)
    min_score: int = Field(default=25, ge=0, le=100)
    visual: bool = True
    allow_overlap: bool = False
    auto_export: bool = False
    batch_style: Style | None = None
    speech: bool = True
    model: str = 'base'
    language: str = 'auto'

class Link(Settings):
    url: str

class Export(BaseModel):
    start: float
    end: float
    vertical: bool = True
    captions: Project | None = None


def get(job_id):
    if job_id not in JOBS: raise HTTPException(404, 'Project not found')
    return JOBS[job_id]


def update(job_id, **values):
    with LOCK:
        job = get(job_id)
        job.update(values)
        p = DATA/job_id/'job.json'
        temp = p.with_suffix('.tmp')
        temp.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')
        temp.replace(p)


def new(settings):
    if settings.model not in ('tiny', 'base', 'small') or settings.language not in ('auto', 'ta', 'en', 'hi'):
        raise HTTPException(400, 'Invalid speech settings')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise HTTPException(400, 'FFmpeg and ffprobe are missing. Follow START_HERE.md, then restart this app.')
    job_id = uuid.uuid4().hex
    (DATA/job_id).mkdir()
    with LOCK: JOBS[job_id] = {'id': job_id, 'title': 'New recording', 'status': 'queued', 'message': 'Queued for processing', 'clips': [], 'exports': [], 'warnings': []}
    update(job_id, settings=settings.model_dump())
    return job_id


def process(job_id, source=None, url=None):
    folder = DATA/job_id
    def progress(status, message):
        if get(job_id).get('cancel_requested'): raise RuntimeError('Cancelled after the current step')
        update(job_id, status=status, message=message)
    try:
        settings = get(job_id)['settings']
        heatmap = get(job_id).get('heatmap',[])
        if url:
            source, title, heatmap = engine.download(url, folder, progress)
            update(job_id, title=title)
        duration = engine.probe(source)
        update(job_id, source=source.name, duration=duration)
        progress('analyzing', 'Measuring audio peaks…')
        audio = engine.extract_audio(source, folder)
        energy = engine.audio_energy(audio)
        segments, language, warnings = [], None, []
        if settings['speech']:
            try:
                segments, language = engine.transcribe(audio, settings['model'], settings['language'], progress)
            except Exception as e:
                warnings.append('Speech analysis unavailable; picks use audio/replay signals only. ' + str(e)[:300])
        if not segments:
            warnings.append('No speech transcript available. Subtitle export is unavailable.')
        scenes=[]
        if settings.get('visual',True):
            progress('analyzing','Scanning visual scene changes…')
            try: scenes=engine.scene_changes(source)
            except Exception as e: warnings.append(str(e)+' Audio and speech analysis are still available.')
        progress('analyzing','Ranking all candidate moments…')
        clips = engine.rank(energy,segments,heatmap,duration,settings['length'],settings['count'],
                            settings.get('min_score',25),scenes,settings.get('allow_overlap',False))
        if settings['count']>0 and len(clips) < settings['count']:
            warnings.append('Fewer non-overlapping clips fit within this recording.')
        update(job_id, status='ready', message='Highlights ready for your review', clips=clips, segments=segments,
               language=language, warnings=warnings, replay_available=bool(heatmap),scene_count=len(scenes),
               heatmap=heatmap,analysis={'requested_length':settings['length'],'count':len(clips),
               'signals':['audio','speech' if segments else None,'replay' if heatmap else None,'scene changes' if scenes else None]})
        if not clips: update(job_id,message='No candidates passed this score filter. Re-analyze with a lower minimum score or use manual trimming.')
        if clips and settings.get('auto_export'): render_batch(job_id,[c['id'] for c in clips],True,settings.get('batch_style'))
        audio.unlink(missing_ok=True)
    except Exception as e:
        update(job_id, status='cancelled' if get(job_id).get('cancel_requested') else 'error', message=str(e)[-2000:] + ('\nIf YouTube blocked access, upload your recording instead.' if url else ''))

@app.get('/')
def home(): return FileResponse(ROOT/'static'/'index.html')

@app.get('/studio')
def studio(): return FileResponse(ROOT/'static'/'studio.html')

@app.get('/api/jobs')
def jobs():
    with LOCK:
        return [{'id': j['id'], 'title': j['title'], 'status': j['status']} for j in reversed(list(JOBS.values()))]

@app.post('/api/link')
def link(req: Link):
    try: url = engine.youtube_url(req.url)
    except ValueError as e: raise HTTPException(400, str(e))
    job_id = new(req)
    POOL.submit(process, job_id, url=url)
    return {'id': job_id}

@app.post('/api/upload')
async def upload(file: UploadFile = File(...), length: int = Form(45), count: int = Form(0),
                 min_score: int = Form(25),visual: bool = Form(True),allow_overlap: bool = Form(False),auto_export: bool = Form(False),
                 speech: bool = Form(True), model: str = Form('base'), language: str = Form('auto')):
    try: settings = Settings(length=length,count=count,min_score=min_score,visual=visual,allow_overlap=allow_overlap,auto_export=auto_export,speech=speech,model=model,language=language)
    except ValueError as e: raise HTTPException(400, str(e))
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in ('.mp4', '.mkv', '.mov', '.webm', '.m4v'): raise HTTPException(400, 'Choose MP4, MKV, MOV, WEBM or M4V.')
    job_id = new(settings)
    source = DATA/job_id/('source'+suffix)
    try:
        with source.open('wb') as out:
            while chunk := await file.read(4*1024*1024): out.write(chunk)
        update(job_id, title=Path(file.filename).name)
        POOL.submit(process, job_id, source=source)
    except Exception:
        update(job_id, status='error', message='Upload failed. Try again.')
        raise
    finally: await file.close()
    return {'id': job_id}

@app.get('/api/jobs/{job_id}')
def status(job_id: str):
    with LOCK:
        return {k: v for k, v in get(job_id).items() if k not in ('segments',)}

@app.get('/api/jobs/{job_id}/source')
def source(job_id: str):
    job = get(job_id)
    if not job.get('source'): raise HTTPException(404, 'Source not ready')
    return FileResponse(DATA/job_id/job['source'])


def render(job_id, req, name):
    job = get(job_id)
    try:
        engine.export_clip(DATA/job_id/job['source'], DATA/job_id/name, req.start, req.end, req.vertical, job.get('segments', []), req.captions, DATA/job_id/'fonts')
        with LOCK:
            exports = [*job['exports'], {'name': name, 'start': req.start, 'end': req.end,
                       'subtitle': (DATA/job_id/Path(name).with_suffix('.srt')).exists(), 'styled': req.captions is not None}]
            update(job_id, exports=exports, status='ready', message='Export ready to download')
    except Exception as e:
        update(job_id, status='ready', message='Export failed: '+str(e)[-1500:])

@app.post('/api/jobs/{job_id}/export')
def export(job_id: str, req: Export):
    with LOCK:
        job = get(job_id)
        if job['status'] != 'ready': raise HTTPException(409, 'Wait until processing finishes.')
        import math
        if not all(math.isfinite(v) for v in (req.start, req.end)) or not 0 <= req.start < req.end <= job['duration']+.05 or req.end-req.start > 180:
            raise HTTPException(400, 'Choose a valid range within the recording, up to 180 seconds.')
        if req.captions and any(c.end > req.end-req.start+.02 for c in req.captions.cues):
            raise HTTPException(400, 'Caption times must fit within the selected clip.')
        name = 'clip-'+uuid.uuid4().hex[:10]+'.mp4'
        update(job_id, status='exporting', message='Rendering MP4… keep the app running')
        POOL.submit(render, job_id, req, name)
    return {'name': name}

@app.get('/api/jobs/{job_id}/files/{name}')
def file(job_id: str, name: str):
    job = get(job_id)
    allowed = {x['name'] for x in job['exports']} | {str(Path(x['name']).with_suffix('.ass')) for x in job['exports'] if x.get('styled')} | {str(Path(x['name']).with_suffix('.srt')) for x in job['exports'] if x['subtitle']}
    if job.get('bundle'): allowed.add(job['bundle'])
    if name not in allowed: raise HTTPException(404)
    return FileResponse(DATA/job_id/name, filename=name)


class SpeechRequest(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    model: str = 'medium'
    language: str = 'mixed'
    glossary: str = Field(default='', max_length=2000)

@app.get('/api/jobs/{job_id}/captions')
def caption_data(job_id: str, start: float = 0, end: float = 0):
    job=get(job_id)
    if not 0 <= start < end <= job.get('duration',0)+.05: raise HTTPException(400,'Invalid clip range')
    generated=job.get('generated_captions')
    if generated and abs(generated['start']-start)<.01 and abs(generated['end']-end)<.01:
        return generated
    return {'start':start,'end':end,'cues':group_words(job.get('segments',[]),start,end-start),
            'model':job['settings'].get('model'),'language':job.get('language'),'source':'initial transcript'}

@app.post('/api/jobs/{job_id}/captions/generate')
def generate_captions(job_id: str, req: SpeechRequest):
    with LOCK:
        job=get(job_id)
        if job['status']!='ready': raise HTTPException(409,'Wait until the current task finishes.')
        if req.model not in ('tiny','base','small','medium','large-v3') or req.language not in ('auto','mixed','ta','en','hi'):
            raise HTTPException(400,'Invalid speech settings')
        if not req.start < req.end <= job['duration']+.05 or req.end-req.start>180: raise HTTPException(400,'Choose a clip up to 180 seconds.')
        update(job_id,status='captioning',message='Preparing selected clip for accurate transcription…')
        POOL.submit(speech_worker,job_id,req)
    return {'status':'captioning'}

def speech_worker(job_id,req):
    folder=DATA/job_id
    audio=folder/'caption-audio.wav'
    try:
        engine.run(['ffmpeg','-y','-v','error','-ss',str(req.start),'-i',str(folder/get(job_id)['source']),'-t',str(req.end-req.start),'-vn','-ac','1','-ar','16000',str(audio)])
        def progress(status,message): update(job_id,status='captioning',message=message)
        segments,lang=engine.transcribe(audio,req.model,req.language,progress,req.glossary)
        cues=group_words(segments,duration=req.end-req.start)
        update(job_id,status='ready',message='Auto captions ready. Review names and mixed-language words.',
               generated_captions={'start':req.start,'end':req.end,'cues':cues,'model':req.model,'language':lang,'source':'selected clip ASR'})
    except Exception as e:
        update(job_id,status='ready',message='Caption generation failed: '+str(e)[-1500:])
    finally: audio.unlink(missing_ok=True)

@app.put('/api/jobs/{job_id}/caption-drafts/{draft_id}')
def save_draft(job_id: str, draft_id: str, project: Project):
    import re
    get(job_id)
    if not re.fullmatch(r'[0-9_-]{1,60}',draft_id): raise HTTPException(400,'Invalid draft ID')
    path=DATA/job_id/('draft-'+draft_id+'.json')
    temp=path.with_suffix('.tmp');temp.write_text(project.model_dump_json(),encoding='utf-8');temp.replace(path)
    return {'saved':True}

@app.get('/api/jobs/{job_id}/caption-drafts/{draft_id}')
def load_draft(job_id: str, draft_id: str):
    import re
    get(job_id)
    if not re.fullmatch(r'[0-9_-]{1,60}',draft_id): raise HTTPException(400,'Invalid draft ID')
    path=DATA/job_id/('draft-'+draft_id+'.json')
    if not path.exists(): raise HTTPException(404,'No saved draft')
    return json.loads(path.read_text(encoding='utf-8'))

@app.get('/api/jobs/{job_id}/fonts')
def fonts(job_id: str):
    get(job_id)
    folder=DATA/job_id/'fonts'
    meta=folder/'index.json'
    return json.loads(meta.read_text(encoding='utf-8')) if meta.exists() else []

@app.post('/api/jobs/{job_id}/fonts')
async def upload_font(job_id: str,file: UploadFile=File(...)):
    get(job_id)
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in ('.ttf','.otf'): raise HTTPException(400,'Use a TTF or OTF font file.')
    content=await file.read(10*1024*1024+1)
    await file.close()
    if len(content)>10*1024*1024: raise HTTPException(400,'Font must be smaller than 10 MB.')
    try:
        from fontTools.ttLib import TTFont
        from io import BytesIO
        import re
        font=TTFont(BytesIO(content))
        family=font['name'].getDebugName(1)
        font.close()
        if not family or not re.fullmatch(r'[\w .\-]{1,80}',family): raise ValueError('Unsupported font family name')
    except Exception: raise HTTPException(400,'This font could not be validated. Use a standard TTF/OTF font.')
    folder=DATA/job_id/'fonts';folder.mkdir(exist_ok=True)
    name=uuid.uuid4().hex+suffix;(folder/name).write_bytes(content)
    with LOCK:
        entries=fonts(job_id);entries.append({'family':family,'file':name})
        (folder/'index.json').write_text(json.dumps(entries),encoding='utf-8')
    return entries[-1]

@app.get('/api/jobs/{job_id}/fonts/{name}')
def font_file(job_id: str,name: str):
    entries=fonts(job_id)
    if name not in {f['file'] for f in entries}: raise HTTPException(404)
    return FileResponse(DATA/job_id/'fonts'/name)



class ClipEdit(BaseModel):
    start: float = Field(ge=0,allow_inf_nan=False)
    end: float = Field(gt=0,allow_inf_nan=False)

@app.patch('/api/jobs/{job_id}/clips/{clip_id}')
def edit_clip(job_id: str,clip_id: int,req: ClipEdit):
    with LOCK:
        job=get(job_id)
        if job['status']!='ready': raise HTTPException(409,'Wait until processing finishes.')
        if not req.start<req.end<=job['duration']+.05 or req.end-req.start>180: raise HTTPException(400,'Invalid clip range')
        clips=[dict(c) for c in job['clips']]
        selected=next((c for c in clips if c['id']==clip_id),None)
        if selected is None: raise HTTPException(404,'Clip not found')
        selected.update(start=req.start,end=req.end)
        update(job_id,clips=clips)
    return selected


@app.post('/api/jobs/{job_id}/clips')
def add_manual_clip(job_id: str,req: ClipEdit):
    with LOCK:
        job=get(job_id)
        if job['status']!='ready': raise HTTPException(409,'Wait until processing finishes.')
        if not req.start<req.end<=job['duration']+.05 or req.end-req.start>180: raise HTTPException(400,'Choose a valid range up to 180 seconds.')
        clip={'id':max([c['id'] for c in job['clips']],default=-1)+1,'start':req.start,'end':req.end,'title':'Your manual clip','text':'','signal_score':0,'reasons':['Manually selected']}
        update(job_id,clips=[*job['clips'],clip])
    return clip

class BatchRequest(BaseModel):
    ids: list[int] = Field(min_length=1)
    vertical: bool = True
    style: Style | None = None

@app.post('/api/jobs/{job_id}/batch-export')
def batch_export(job_id: str,req: BatchRequest):
    with LOCK:
        job=get(job_id)
        if job['status']!='ready': raise HTTPException(409,'Wait until processing finishes.')
        if req.style and not job.get('segments'): raise HTTPException(400,'No transcript is available. Generate/review captions in the caption studio first, or export without a caption template.')
        known={c['id'] for c in job['clips']}
        if any(i not in known for i in req.ids): raise HTTPException(400,'Unknown clip selection')
        ids=list(dict.fromkeys(req.ids))
        update(job_id,status='exporting',message=f'Queued {len(ids)} clip exports',cancel_requested=False)
        POOL.submit(render_batch,job_id,ids,req.vertical,req.style)
    return {'queued':len(ids)}

def render_batch(job_id,ids,vertical,style=None):
    job=get(job_id);folder=DATA/job_id
    exports=list(job.get('exports',[]));batch=[]
    try:
        if style and not job.get('segments'): raise ValueError('No transcript is available for batch captions.')
        candidates={c['id']:c for c in job['clips']}
        for i,clip_id in enumerate(ids):
            if get(job_id).get('cancel_requested'): raise RuntimeError('Batch stopped after the current clip.')
            clip=candidates[clip_id]
            update(job_id,status='exporting',message=f'Rendering clip {i+1} of {len(ids)}',batch_progress={'done':i,'total':len(ids)})
            name='clip-'+uuid.uuid4().hex[:10]+'.mp4'
            project=Project(style=Style.model_validate(style) if isinstance(style,dict) else style,cues=group_words(job.get('segments',[]),clip['start'],clip['end']-clip['start'])) if style else None
            engine.export_clip(folder/job['source'],folder/name,clip['start'],clip['end'],vertical,job.get('segments',[]),project,folder/'fonts')
            exports.append({'name':name,'start':clip['start'],'end':clip['end'],'subtitle':(folder/Path(name).with_suffix('.srt')).exists(),'styled':project is not None})
            batch.append(name)
            update(job_id,exports=exports)
        bundle='clips-'+uuid.uuid4().hex[:10]+'.zip'
        with zipfile.ZipFile(folder/bundle,'w',compression=zipfile.ZIP_STORED) as archive:
            for name in batch:
                archive.write(folder/name,name)
                subtitle=folder/Path(name).with_suffix('.srt')
                if subtitle.exists(): archive.write(subtitle,subtitle.name)
        update(job_id,status='ready',message=f'{len(batch)} clips exported. Download individually or as one bundle.',bundle=bundle,batch_progress={'done':len(ids),'total':len(ids)})
    except Exception as e:
        update(job_id,status='ready',message=str(e) if get(job_id).get('cancel_requested') else 'Batch export failed: '+str(e)[-1000:],exports=exports)

@app.post('/api/jobs/{job_id}/cancel')
def cancel(job_id: str):
    job=get(job_id)
    if job['status'] in ('ready','error','cancelled'): return {'message':'No active task'}
    update(job_id,cancel_requested=True,message='Stop requested. The current FFmpeg step may finish first.')
    return {'message':'Stop requested'}

class Reanalyze(Settings): pass

@app.post('/api/jobs/{job_id}/reanalyze')
def reanalyze(job_id: str,req: Reanalyze):
    with LOCK:
        job=get(job_id)
        if job['status']!='ready': raise HTTPException(409,'Wait until processing finishes.')
        if not job.get('source'): raise HTTPException(400,'No downloaded source')
        if req.model not in ('tiny','base','small') or req.language not in ('auto','ta','en','hi'): raise HTTPException(400,'Invalid speech settings')
        update(job_id,status='queued',settings=req.model_dump(),cancel_requested=False,message='Re-analyzing the saved recording…')
        POOL.submit(process,job_id,source=DATA/job_id/job['source'])
    return {'queued':True}

@app.get('/api/updates')
def updates(): return updater.info()

@app.post('/api/updates/check')
def check_updates(): return updater.info(check=True)

@app.get('/api/version')
def version(): return {'name':'Yasar Cut','version':updater.VERSION}

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=8765)
