import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from captions import Project, Style, group_words, make_ass
import engine

class CaptionTests(unittest.TestCase):
    def test_templates_and_rejected_input(self):
        templates=json.loads((Path(__file__).resolve().parents[1]/'static'/'templates.json').read_text())
        self.assertGreaterEqual(len(templates),10)
        for t in templates: Style.model_validate(t)
        for unsafe in ({'font':'Arial,Injected'},{'animation':'arbitrary-script'},{'color':'url(evil)'},{'size':1000}):
            with self.assertRaises(ValueError): Style.model_validate(unsafe)
        with self.assertRaises(ValueError):
            Project.model_validate({'cues':[{'start':0,'end':2,'text':'a'},{'start':1,'end':3,'text':'b'}]})

    def test_measured_words_and_edit_reset(self):
        segments=[{'start':10,'end':12,'text':'Hello Yasar','words':[{'start':10.2,'end':10.6,'word':'Hello'},{'start':11,'end':11.7,'word':'Yasar'}]}]
        cues=group_words(segments,10,2)
        self.assertEqual(cues[0]['words'][1]['start'],1)
        p=Project.model_validate({'cues':cues})
        self.assertEqual(len(p.cues[0].words),2)
        cues[0]['text']='Changed text now'
        self.assertFalse(Project.model_validate({'cues':cues}).cues[0].words)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.ass'
            make_ass({'cues':[{'start':0,'end':1,'text':r'hello {\pos(0,0)}'}]},path)
            self.assertNotIn(r'{\pos(0,0)}',path.read_text())

    def test_all_animations_render_real_mp4_and_styles_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);source=folder/'source.mp4'
            engine.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=c=black:s=320x180:r=12:d=1','-c:v','libx264','-pix_fmt','yuv420p',str(source)])
            for animation in ('none','fade','pop','slide-up','slide-left','typewriter','word-highlight','karaoke'):
                with self.subTest(animation=animation):
                    project=Project.model_validate({'style':{'animation':animation,'font':'DejaVu Sans','y':50,'size':70},'cues':[{'start':0,'end':1,'text':'Hello Yasar','words':[{'word':'Hello','start':0,'end':.5},{'word':'Yasar','start':.5,'end':1}]}]})
                    output=folder/(animation+'.mp4')
                    engine.export_clip(source,output,0,1,False,[],project)
                    self.assertGreater(output.stat().st_size,1000)
                    self.assertIn('Hello Yasar',output.with_suffix('.srt').read_text())
                    self.assertIn('[Events]',output.with_suffix('.ass').read_text())
                    pixels=engine.run(['ffmpeg','-v','error','-ss','0.4','-i',str(output),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
                    self.assertGreater(sum(pixels),10000,'Caption text was not visible in rendered output')
            # Exercise portrait rendering with burned captions as a separate filter graph.
            engine.export_clip(source,folder/'portrait.mp4',0,1,True,[],project)
            self.assertAlmostEqual(engine.probe(folder/'portrait.mp4'),1,delta=.2)

    def test_speech_worker_uses_clip_and_glossary(self):
        import app as server
        from fastapi.testclient import TestClient
        client=TestClient(server.app)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'test.mp4'
            engine.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=s=320x180:r=12:d=2','-f','lavfi','-i','sine=duration=2','-c:v','libx264','-c:a','aac','-shortest',str(source)])
            jid=server.new(server.Settings(speech=False))
            target=server.DATA/jid/'source.mp4';target.write_bytes(source.read_bytes())
            server.update(jid,status='ready',source='source.mp4',duration=2)
            req=server.SpeechRequest(start=.5,end=1.5,language='mixed',model='medium',glossary='Yasar, PySpark')
            transcript=[{'start':.1,'end':.9,'text':'Hello Yasar','words':[{'start':.1,'end':.4,'word':'Hello'},{'start':.5,'end':.9,'word':'Yasar'}]}]
            with patch('engine.transcribe',return_value=(transcript,'ta')) as model:
                server.speech_worker(jid,req)
                self.assertEqual(model.call_args.args[1:3],('medium','mixed'))
                self.assertEqual(model.call_args.args[-1],'Yasar, PySpark')
            result=client.get(f'/api/jobs/{jid}/captions?start=0.5&end=1.5')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['cues'][0]['text'],'Hello Yasar')
            project={'version':1,'style':Style().model_dump(),'cues':result.json()['cues']}
            response=client.put(f'/api/jobs/{jid}/caption-drafts/500_1500',json=project)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(client.get(f'/api/jobs/{jid}/caption-drafts/500_1500').json(),project)
            self.assertEqual(client.post(f'/api/jobs/{jid}/export',json={'start':.5,'end':1.5,'captions':{'cues':[{'start':0,'end':2,'text':'Out of bounds'}]}}).status_code,400)
            font=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
            if font.exists():
                response=client.post(f'/api/jobs/{jid}/fonts',files={'file':('DejaVuSans.ttf',font.read_bytes(),'font/ttf')})
                self.assertEqual(response.status_code,200,response.text)
                project['style']['font']=response.json()['family']
                self.assertEqual(client.get(f"/api/jobs/{jid}/fonts/{response.json()['file']}").status_code,200)
            response=client.post(f'/api/jobs/{jid}/export',json={'start':.5,'end':1.5,'vertical':True,'captions':project})
            self.assertEqual(response.status_code,200,response.text)
            import time
            deadline=time.monotonic()+30
            while server.get(jid)['status']=='exporting' and time.monotonic()<deadline: time.sleep(.1)
            self.assertTrue(server.get(jid)['exports'],server.get(jid)['message'])
            filename=response.json()['name']
            self.assertEqual(client.get(f'/api/jobs/{jid}/files/{filename[:-4]}.ass').status_code,200)


if __name__=='__main__': unittest.main()
