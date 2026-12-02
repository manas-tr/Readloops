"""Actual local CPU smoke test using existing public FLEURS clips, not learner data."""
import json
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4


def main():
    root = Path(__file__).resolve().parents[1]
    results = []
    with tempfile.TemporaryDirectory(prefix='readloops-worker-check-') as folder:
        os.environ['READLOOPS_DB'] = str(Path(folder)/'smoke.sqlite3')
        os.environ['READLOOPS_CALIBRATION'] = str(Path(folder)/'no-calibration.json')
        os.environ.pop('READLOOPS_PILOT_ID',None)
        from fastapi.testclient import TestClient
        from main import app
        from database import _engine
        with TestClient(app) as client:
            for language in ('en','el'):
                identifier = str(uuid4())
                row = client.post('/api/sessions',json={'id':identifier,'passage_id':language+'-practice-bookshop'}).json()
                audio = (root/'data/benchmarks/fleurs'/f'{language}-00.wav').read_bytes()
                response = client.put(f'/api/sessions/{identifier}/audio',content=audio,headers={'If-Match':str(row['revision']),'Content-Type':'audio/wav'})
                response.raise_for_status()
                job = client.post(f'/api/sessions/{identifier}/jobs').json()
                assert client.post(f'/api/sessions/{identifier}/jobs').json()['id']==job['id']
                deadline = time.monotonic()+240
                crashed = False
                while time.monotonic()<deadline:
                    job = client.get('/api/jobs/'+job['id']).json()
                    if language=='en' and job['state']=='running' and not crashed:
                        process = app.state.inference_worker.process
                        if process and process.pid and process.is_alive():
                            process.terminate(); process.join(5); crashed=True
                    if job['state'] in ('completed','failed','cancelled'):
                        break
                    time.sleep(.25)
                assert job['state']=='completed',job
                result = job['result']
                assert result['text'].strip() and result['language']==language
                assert result['confidence']['score'] is None
                assert not result['selective_feedback']['suggestions']
                assert not result['routing']['used_cascade']
                if language=='en':
                    assert crashed and job['attempts']==2
                results.append({'language':language,'completed':True,'attempts':job['attempts'],
                                'crash_recovered':crashed,'audio_seconds':result['audio_seconds'],
                                'processing_seconds':result['processing_seconds'],
                                'end_to_end_seconds':result['end_to_end_seconds'],
                                'model':result['model'],'review_required':result['review_required']})
                print(json.dumps(results[-1]),flush=True)
            # Real process cancellation must stop without publishing a result.
            identifier = str(uuid4())
            row=client.post('/api/sessions',json={'id':identifier,'passage_id':'en-practice-market'}).json()
            client.put(f'/api/sessions/{identifier}/audio',content=audio,headers={'If-Match':str(row['revision'])}).raise_for_status()
            job=client.post(f'/api/sessions/{identifier}/jobs').json()
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                job=client.get('/api/jobs/'+job['id']).json()
                if job['state']=='running': break
                time.sleep(.1)
            assert job['state']=='running'
            client.post('/api/jobs/'+job['id']+'/cancel').raise_for_status()
            time.sleep(2)
            job=client.get('/api/jobs/'+job['id']).json()
            assert job['state']=='cancelled' and job['result'] is None
            print('Real process cancellation passed.',flush=True)
        _engine(os.environ['READLOOPS_DB']).dispose(); _engine.cache_clear()
    report={'kind':'public-audio-integration-smoke','languages':results,'real_cancellation':True,
            'notice':'Two public clips only. Tests queue recovery, cancellation and actual CPU inference; not an accuracy benchmark or evidence of learner benefit.'}
    (root/'reports/advanced-inference-smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
