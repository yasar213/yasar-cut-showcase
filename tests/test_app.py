import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEMP = tempfile.TemporaryDirectory()
os.environ['STREAMCUT_DATA'] = str(Path(TEMP.name)/'projects')
import app as server
import engine
from fastapi.testclient import TestClient

class StreamcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.source = Path(TEMP.name)/'sample.mp4'
        engine.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=15:duration=8',
                    '-f','lavfi','-i','sine=frequency=700:sample_rate=16000:duration=8',
                    '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(cls.source)])

    def wait(self, job_id):
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            job=self.client.get('/api/jobs/'+job_id).json()
            if job['status'] in ('ready','error'): return job
            time.sleep(.1)
        self.fail('job did not finish')

    def test_real_upload_rank_export_and_download(self):
        with self.source.open('rb') as f:
            response=self.client.post('/api/upload',files={'file':('sample.mp4',f,'video/mp4')},data={'speech':'false','length':'15','count':'3','min_score':'0'})
        self.assertEqual(response.status_code,200,response.text)
        job_id=response.json()['id']
        job=self.wait(job_id)
        self.assertEqual(job['status'],'ready',job)
        self.assertEqual(len(job['clips']),1)
        self.assertTrue(job['warnings'])
        self.assertEqual(self.client.get('/api/jobs/'+job_id+'/source',headers={'Range':'bytes=0-50'}).status_code,206)
        # Exercise subtitle rebasing and both render formats through the API.
        server.update(job_id,segments=[{'start':.5,'end':2.5,'text':'Example speech'}])
        for vertical in (False,True):
            response=self.client.post('/api/jobs/'+job_id+'/export',json={'start':1,'end':3,'vertical':vertical})
            self.assertEqual(response.status_code,200,response.text)
            job=self.wait(job_id)
            self.assertEqual(len(job['exports']),1 if not vertical else 2,job)
            name=response.json()['name']
            output=Path(os.environ['STREAMCUT_DATA'])/job_id/name
            self.assertAlmostEqual(engine.probe(output),2,delta=.3)
            info=json.loads(engine.run(['ffprobe','-v','error','-show_streams','-of','json',str(output)]))
            v=next(s for s in info['streams'] if s['codec_type']=='video')
            self.assertEqual((v['width'],v['height']),(720,1280) if vertical else (320,180))
            self.assertEqual(self.client.get(f'/api/jobs/{job_id}/files/{name}').status_code,200)
            subtitle=self.client.get(f'/api/jobs/{job_id}/files/{name[:-4]}.srt')
            self.assertIn('00:00:00,000 --> 00:00:01,500',subtitle.text)
        self.assertEqual(self.client.post('/api/jobs/'+job_id+'/export',json={'start':-1,'end':3}).status_code,400)
        self.assertEqual(self.client.get('/api/jobs/'+job_id+'/files/job.json').status_code,404)

    def test_url_validation(self):
        self.assertEqual(engine.youtube_url('https://youtu.be/abcdefghijk?t=9'),'https://www.youtube.com/watch?v=abcdefghijk')
        for url in ('https://evil.test/watch?v=abcdefghijk','https://youtube.com.evil.test/watch?v=abcdefghijk','file:///tmp/test','https://youtube.com/playlist?list=abc'):
            with self.assertRaises(ValueError): engine.youtube_url(url)
        self.assertEqual(self.client.post('/api/link',json={'url':'http://localhost/test'}).status_code,400)

    def test_rank_and_safety(self):
        import numpy as np
        energy=np.zeros(120);energy[40:60]=1
        clips=engine.rank(energy,[],[],120,20,4)
        self.assertLessEqual(clips[0]['start'],40)
        self.assertGreaterEqual(clips[0]['end'],55)
        for i,a in enumerate(clips):
            for b in clips[i+1:]: self.assertLessEqual(min(a['end'],b['end'])-max(a['start'],b['start']),0)
        self.assertEqual(self.client.post('/api/link',headers={'Origin':'https://example.com'},json={'url':'x'}).status_code,403)
        self.assertEqual(self.client.get('/',headers={'Host':'evil.test'}).status_code,400)
        self.assertEqual(self.client.get('/').status_code,200)

if __name__=='__main__': unittest.main()
