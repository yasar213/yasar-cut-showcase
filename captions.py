"""Validated caption projects and portable, animated ASS rendering."""
import math
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Style(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(default='Custom', min_length=1, max_length=64)
    font: str = Field(default='Arial', pattern=r'^[\w .\-]{1,80}$')
    size: int = Field(default=54, ge=20, le=120)
    bold: bool = True
    italic: bool = False
    color: str = Field(default='#FFFFFF', pattern=r'^#[0-9A-Fa-f]{6}$')
    accent: str = Field(default='#D6F76C', pattern=r'^#[0-9A-Fa-f]{6}$')
    outline_color: str = Field(default='#101715', pattern=r'^#[0-9A-Fa-f]{6}$')
    outline: int = Field(default=3, ge=0, le=12)
    shadow: int = Field(default=2, ge=0, le=12)
    background: bool = False
    background_color: str = Field(default='#101715', pattern=r'^#[0-9A-Fa-f]{6}$')
    background_opacity: int = Field(default=80, ge=0, le=100)
    x: int = Field(default=50, ge=10, le=90)
    y: int = Field(default=73, ge=10, le=90)
    width: int = Field(default=86, ge=35, le=95)
    words_per_line: int = Field(default=4, ge=1, le=8)
    uppercase: bool = False
    animation: Literal['none','fade','pop','slide-up','slide-left','typewriter','word-highlight','karaoke'] = 'pop'
    animation_ms: int = Field(default=180, ge=50, le=1000)

class Cue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=1000)
    words: list[dict] = Field(default_factory=list, max_length=200)
    @model_validator(mode='after')
    def ordered(self):
        if self.end <= self.start: raise ValueError('Caption end must follow start.')
        if not self.text.strip(): raise ValueError('Caption text is empty.')
        return self

class Project(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: Literal[1] = 1
    style: Style = Field(default_factory=Style)
    cues: list[Cue] = Field(default_factory=list, max_length=2000)
    @model_validator(mode='after')
    def validate_timeline(self):
        ordered = sorted(self.cues, key=lambda c: c.start)
        for i, cue in enumerate(ordered):
            if i and cue.start < ordered[i-1].end - .005:
                raise ValueError('Captions overlap. Adjust their start/end times.')
            # Keep only finite, monotonic timings matching the edited text.
            ws = cue.words
            valid = len(ws) == len(cue.text.split())
            previous = cue.start
            for w in ws:
                try:
                    a,b=float(w['start']),float(w['end'])
                    valid &= math.isfinite(a) and math.isfinite(b) and cue.start-.02 <= a < b <= cue.end+.02 and a >= previous-.02
                    previous=b
                except (KeyError, TypeError, ValueError): valid=False
            if not valid or ' '.join(str(w.get('word','')).strip() for w in ws).split() != cue.text.split(): cue.words=[]
        self.cues=ordered
        return self


def group_words(segments, offset=0, duration=None, group=4):
    """Short captions from ASR words; retain measured timing rather than estimating."""
    cues=[]
    for segment in segments:
        words=segment.get('words') or []
        if not words:
            words=[{'start':segment['start'],'end':segment['end'],'word':segment['text']}]
        current=[]
        for w in words:
            a=max(0,float(w['start'])-offset)
            b=float(w['end'])-offset
            if duration is not None: b=min(duration,b)
            if b<=a: continue
            if current and (len(current)>=group or a-current[-1]['end']>.65):
                cues.append({'start':current[0]['start'],'end':current[-1]['end'],'text':' '.join(x['word'] for x in current),'words':current})
                current=[]
            current.append({'start':round(a,3),'end':round(b,3),'word':str(w['word']).strip(),**({'probability':w['probability']} if 'probability' in w else {})})
        if current: cues.append({'start':current[0]['start'],'end':current[-1]['end'],'text':' '.join(x['word'] for x in current),'words':current})
    # ASR can emit slightly overlapping boundaries.
    for i in range(len(cues)-1): cues[i]['end']=min(cues[i]['end'],cues[i+1]['start'])
    return [c for c in cues if c['end']>c['start'] and c['text'].strip()]


def ass_time(seconds):
    cs=max(0,round(seconds*100))
    return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'


def color(hexcode,alpha=0): return f'&H{alpha:02X}{hexcode[5:7]}{hexcode[3:5]}{hexcode[1:3]}&'


def safe_text(value):
    # Never let user text become ASS override tags or escapes.
    return value.replace('\\','＼').replace('{','｛').replace('}','｝').replace('\r','').replace('\n',' ')


def word_times(cue):
    tokens=cue.text.split()
    if cue.words: return cue.words
    step=(cue.end-cue.start)/max(1,len(tokens))
    return [{'word':word,'start':cue.start+i*step,'end':cue.start+(i+1)*step} for i,word in enumerate(tokens)]


def make_ass(project, path, width=720, height=1280):
    if not isinstance(project,Project): project=Project.model_validate(project)
    s=project.style
    # Size is expressed against a 720-wide canvas for both preview and export.
    size=s.size*width/720
    x,y=round(width*s.x/100),round(height*s.y/100)
    border=3 if s.background else 1
    alpha=round(255*(1-s.background_opacity/100))
    style=f'Style: Main,{s.font},{size:.2f},{color(s.color)},{color(s.accent)},{color(s.background_color,alpha) if s.background else color(s.outline_color)},{color(s.background_color,alpha) if s.background else color("#000000",100)},{-1 if s.bold else 0},{-1 if s.italic else 0},0,0,100,100,0,0,{border},{s.outline*width/720:.2f},{s.shadow*width/720:.2f},5,10,10,10,1'
    lines=['[Script Info]','ScriptType: v4.00+',f'PlayResX: {width}',f'PlayResY: {height}','WrapStyle: 2','ScaledBorderAndShadow: yes','[V4+ Styles]',
           'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',style,'[Events]',
           'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    def event(a,b,tags,body):
        if b>a: lines.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Main,,0,0,0,,{{\\an5{tags}}}{body}')
    for cue in project.cues:
        tokens=cue.text.upper().split() if s.uppercase else cue.text.split()
        # Explicit word breaks shared with canvas preview.
        def body(highlight=None, visible=None):
            out=[]
            for i,t in enumerate(tokens[:visible] if visible is not None else tokens):
                sep=r'\N' if i and i%s.words_per_line==0 else (' ' if i else '')
                token=safe_text(t)
                if highlight==i: token='{\\1c'+color(s.accent)+'}'+token+'{\\1c'+color(s.color)+'}'
                out.append(sep+token)
            return ''.join(out)
        ms=min(s.animation_ms,max(1,round((cue.end-cue.start)*500)))
        pos=f'\\pos({x},{y})'
        if s.animation=='fade': pos+=f'\\fad({ms},{ms})'
        elif s.animation=='pop': pos+=f'\\fscx75\\fscy75\\t(0,{ms},\\fscx100\\fscy100)'
        elif s.animation=='slide-up': pos=f'\\move({x},{y+round(height*.04)},{x},{y},0,{ms})'
        elif s.animation=='slide-left': pos=f'\\move({x+round(width*.08)},{y},{x},{y},0,{ms})'
        if s.animation=='word-highlight':
            ws=word_times(cue)
            if ws[0]['start']>cue.start: event(cue.start,ws[0]['start'],pos,body())
            for i,w in enumerate(ws):
                b=ws[i+1]['start'] if i+1<len(ws) else cue.end
                event(max(cue.start,w['start']),min(cue.end,b),pos,body(i))
        elif s.animation=='typewriter':
            for i in range(len(tokens)):
                a=cue.start+i*ms/1000/max(1,len(tokens))
                b=cue.start+(i+1)*ms/1000/max(1,len(tokens)) if i+1<len(tokens) else cue.end
                event(a,b,pos,body(visible=i+1))
        elif s.animation=='karaoke':
            ws=word_times(cue); out=[]; previous=cue.start
            # \kf sweeps SecondaryColour -> PrimaryColour. Reverse colors to use accent as active fill.
            for i,w in enumerate(ws):
                gap=max(0,round((w['start']-previous)*100))
                if gap: out.append('{\\k'+str(gap)+'}')
                sep=r'\N' if i and i%s.words_per_line==0 else (' ' if i else '')
                out.append(sep+'{\\kf'+str(max(1,round((w['end']-w['start'])*100)))+'}'+safe_text(tokens[i]))
                previous=w['end']
            event(cue.start,cue.end,pos+'\\1c'+color(s.accent)+'\\2c'+color(s.color),''.join(out))
        else: event(cue.start,cue.end,pos,body())
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return path


def make_srt(project):
    from engine import srt_time
    return '\n'.join(f'{i+1}\n{srt_time(c.start)} --> {srt_time(c.end)}\n{c.text}\n' for i,c in enumerate(project.cues))
