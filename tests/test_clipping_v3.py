import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as server
import engine
import updater
from fastapi.testclient import TestClient

class ClippingV3Tests(unittest.TestCase):
    def test_all_mode_custom_duration_overlap_and_threshold(self):
        energy=np.array([.1 if i%70<45 else .9 for i in range(1800)])
        clips=engine.rank(energy,[],[],1800,50,0,0)
        self.assertGreater(len(clips),12)
        self.assertTrue(all(abs(c['end']-c['start']-50)<.02 for c in clips))
        overlapping=engine.rank(energy,[],[],1800,50,0,0,allow_overlap=True)
        self.assertGreater(len(overlapping),len(clips))
        self.assertFalse(engine.rank(np.zeros(100),[],[],100,30,0,25))
        self.assertEqual(server.Settings(length=50,count=0).count,0)
        with self.assertRaises(ValueError): server.Settings(length=200)

    def test_scene_detection_and_batch_zip_and_saved_trim(self):
        client=TestClient(server.app)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'scenes.mp4'
            engine.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=c=red:s=320x180:r=12:d=2','-f','lavfi','-i','color=c=blue:s=320x180:r=12:d=2','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libx264',str(source)])
            self.assertTrue(engine.scene_changes(source))
            jid=server.new(server.Settings(speech=False))
            target=server.DATA/jid/'source.mp4';target.write_bytes(source.read_bytes())
            server.update(jid,status='ready',source='source.mp4',duration=4,clips=[{'id':0,'start':0,'end':1,'title':'One','text':'','signal_score':80,'reasons':[]}],segments=[{'start':0,'end':4,'text':'Sample captions'}])
            response=client.patch(f'/api/jobs/{jid}/clips/0',json={'start':.2,'end':1.4})
            self.assertEqual(response.status_code,200)
            response=client.post(f'/api/jobs/{jid}/clips',json={'start':2,'end':3.2})
            self.assertEqual(response.status_code,200)
            self.assertEqual(client.patch(f'/api/jobs/{jid}/clips/0',json={'start':3,'end':2}).status_code,400)
            response=client.post(f'/api/jobs/{jid}/batch-export',json={'ids':[0,response.json()['id']],'vertical':False,'style':{'animation':'word-highlight','font':'DejaVu Sans'}})
            self.assertEqual(response.status_code,200,response.text)
            deadline=time.monotonic()+30
            while server.get(jid)['status']=='exporting' and time.monotonic()<deadline: time.sleep(.1)
            job=server.get(jid)
            self.assertEqual(len(job['exports']),2,job['message'])
            self.assertAlmostEqual(engine.probe(server.DATA/jid/job['exports'][0]['name']),1.2,delta=.2)
            self.assertEqual(client.get(f"/api/jobs/{jid}/files/{job['bundle']}").status_code,200)
            import zipfile
            with zipfile.ZipFile(server.DATA/jid/job['bundle']) as archive:
                self.assertEqual(len(archive.namelist()),4)
            server.update(jid,status='queued')
            self.assertEqual(client.post(f'/api/jobs/{jid}/cancel').status_code,200)
            server.process(jid,source=target)
            self.assertEqual(server.get(jid)['status'],'cancelled')
            self.assertEqual(client.get('/api/version').json()['name'],'Yasar Cut')

    def test_updater_fast_forward_preserves_data_and_blocks_source_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def command(*args):
                p=subprocess.run(['git','-C',str(root),*args],capture_output=True,text=True,check=True)
                return p.stdout.strip()
            command('init','-b','main');command('config','user.email','tests@example.test');command('config','user.name','Tests')
            (root/'app.py').write_text('version=1')
            command('add','app.py');command('commit','-m','initial')
            command('checkout','-b','release');(root/'app.py').write_text('version=2');command('commit','-am','update');latest=command('rev-parse','HEAD')
            command('checkout','main');command('remote','add','origin','https://github.com/example/yasar-cut.git');command('update-ref','refs/remotes/origin/main',latest)
            (root/'data').mkdir();(root/'data'/'recording.txt').write_text('keep me')
            actual=updater.git
            def local_git(root,*args): return '' if args[0]=='fetch' else actual(root,*args)
            with patch.object(updater,'git',side_effect=local_git):
                self.assertTrue(updater.apply(root)['applied'])
                self.assertEqual((root/'app.py').read_text(),'version=2')
                self.assertEqual((root/'data'/'recording.txt').read_text(),'keep me')
                (root/'app.py').write_text('my edits')
                self.assertTrue(updater.info(root,check=True)['blocked'])
                self.assertEqual((root/'app.py').read_text(),'my edits')
            with tempfile.TemporaryDirectory() as empty:
                self.assertFalse(updater.info(Path(empty))['connected'])

if __name__=='__main__': unittest.main()
