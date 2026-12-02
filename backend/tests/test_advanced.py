import json
import os
from pathlib import Path
import random
import sys
import tempfile
import time
import unittest
from contextlib import closing
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from database import _engine,transaction,InferenceJob,LearningReward
from sqlmodel import select
from content import BY_ID
from jobs import claim,heartbeat,publish,failure
from learning import ACTIONS,FEATURES,VERSION,REWARD,action_distribution
from ope import evaluate,compare_policies
from calibration import train,signature,features,assess,load_artifact


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name)/'test.sqlite3')
        self.env = patch.dict(os.environ,{'READLOOPS_DB':self.path,'READLOOPS_CALIBRATION':str(Path(self.folder.name)/'absent.json')})
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        _engine(self.path).dispose(); _engine.cache_clear()
        self.env.stop(); self.folder.cleanup()

    def create(self,passage='en-practice-bookshop',mode='learning-comparison'):
        response = self.client.post('/api/sessions',json={'id':str(uuid4()),'passage_id':passage,'mode':mode})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def audio(self,row,data=b'fixture audio'):
        response = self.client.put(f"/api/sessions/{row['id']}/audio",content=data,headers={'If-Match':str(row['revision'])})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def job(self,row):
        response = self.client.post(f"/api/sessions/{row['id']}/jobs")
        self.assertEqual(response.status_code,202,response.text)
        return response.json()

    def reviewed(self,row):
        draft = {**row['draft'],'transcript':BY_ID[row['passage_id']]['text'],'compared':True,'transcript_reviewed':True,'step':1}
        response = self.client.put(f"/api/sessions/{row['id']}",json={'revision':row['revision'],'write_id':str(uuid4()),'draft':draft})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def assign(self,row):
        response = self.client.post(f"/api/sessions/{row['id']}/exercise")
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def finish(self,row):
        self.client.post(f"/api/sessions/{row['id']}/answer",json={'choice':0})
        response = self.client.post(f"/api/sessions/{row['id']}/finish")
        self.assertEqual(response.status_code,200,response.text)

    def test_queue_deduplicates_and_single_slot(self):
        row = self.audio(self.create())
        a,b = self.job(row),self.job(row)
        self.assertEqual(a['id'],b['id'])
        claimed = claim('owner-a')
        self.assertIsNone(claim('owner-b'))
        self.assertTrue(heartbeat('owner-a',*claimed))
        self.assertFalse(heartbeat('owner-b',*claimed))

    def test_cancellation_fences_late_results_and_retry(self):
        job = self.job(self.audio(self.create()))
        identifier,token = claim('owner')
        self.assertEqual(self.client.post(f'/api/jobs/{identifier}/cancel').json()['state'],'cancelled')
        self.assertFalse(publish(identifier,token,{'text':'late'}))
        self.assertEqual(self.client.post(f'/api/jobs/{identifier}/retry').json()['state'],'queued')
        newer = claim('owner')
        self.assertNotEqual(newer[1],token)

    def test_expired_lease_recovers_without_duplicate_result(self):
        self.job(self.audio(self.create()))
        identifier,token = claim('owner')
        with transaction() as db:
            job = db.get(InferenceJob,identifier); job.lease_until=0; db.add(job)
        recovered = claim('owner')
        self.assertNotEqual(recovered[1],token)
        self.assertFalse(publish(identifier,token,{'text':'late'}))
        self.assertTrue(publish(*recovered,{'text':'current','language':'en'}))
        self.assertFalse(publish(*recovered,{'text':'duplicate'}))
        self.assertEqual(self.client.get(f'/api/jobs/{identifier}').json()['result']['text'],'current')

    def test_new_audio_invalidates_old_job(self):
        row = self.audio(self.create())
        job = self.job(row)
        identifier,token = claim('owner')
        self.audio(row,b'new fixture audio')
        self.assertFalse(publish(identifier,token,{'text':'old'}))
        self.assertEqual(self.client.post(f'/api/jobs/{identifier}/retry').status_code,409)
        self.assertNotEqual(self.job(row)['id'],job['id'])

    def test_queue_backpressure(self):
        for i in range(4):
            self.job(self.audio(self.create(),str(i).encode()))
        row = self.audio(self.create())
        self.assertEqual(self.client.post(f"/api/sessions/{row['id']}/jobs").status_code,429)

    def test_attempt_limit_and_deletion(self):
        row = self.audio(self.create()); job = self.job(row)
        for _ in range(3):
            claimed = claim('owner'); failure(*claimed,'crash',recover=True)
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}").json()['state'],'failed')
        self.assertEqual(self.client.post(f"/api/jobs/{job['id']}/retry").status_code,409)
        self.assertEqual(self.client.delete(f"/api/sessions/{row['id']}").status_code,200)
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}").status_code,404)

    def test_reward_is_delayed_once_and_language_separate(self):
        first = self.assign(self.reviewed(self.create()))
        self.assertEqual(first['decision']['version'],VERSION)
        self.assertAlmostEqual(sum(first['decision']['probabilities'].values()),1)
        self.assertTrue(all(p>0 for p in first['decision']['probabilities'].values()))
        self.finish(first)
        self.assertEqual(self.client.get('/api/lab/report?language=en').json()['ope']['observed'],0)
        second = self.reviewed(self.create('en-practice-market'))
        self.assign(second); self.assign(second)
        report = self.client.get('/api/lab/report?language=en').json()
        self.assertEqual(report['ope']['observed'],1)
        self.assertEqual(report['ope']['missing_rewards'],1)
        self.assertEqual(self.client.get('/api/lab/report?language=el').json()['ope']['assigned'],0)
        self.client.delete(f"/api/sessions/{second['id']}")
        self.assertEqual(self.client.get('/api/lab/report?language=en').json()['ope']['observed'],0)

    def test_unreviewed_and_evaluation_do_not_train(self):
        first = self.assign(self.create()); self.finish(first)
        self.assign(self.reviewed(self.create('en-practice-market')))
        self.assertEqual(self.client.get('/api/lab/report?language=en').json()['ope']['observed'],0)
        evaluation = self.assign(self.create('en-eval-garden'))
        self.assertTrue(evaluation['decision']['evaluation'])
        self.assertNotEqual(evaluation['decision']['version'],VERSION)

    def test_linucb_changes_after_observed_reward(self):
        x = [1.,0,0,0,0,.5,.3,1]
        before,_ = action_distribution('linucb',x,[],ACTIONS[0])
        records = [({'action_key':ACTIONS[0],'features':x},1.) for _ in range(10)]
        after,_ = action_distribution('linucb',x,records,ACTIONS[0])
        self.assertGreater(after[ACTIONS[0]],before[ACTIONS[0]])
        self.assertTrue(all(p>0 for p in after.values()))

    def fixture_logs(self):
        return [{'id':str(i),'participant':f'p{i//6}','language':'en','version':VERSION,'features':[1.,0,0,0,0,.5,.3,1],
                 'action':ACTIONS[i%6],'behavior':{a:1/6 for a in ACTIONS},'reward':.7,'reward_definition':REWARD} for i in range(60)]

    def test_ope_known_value_cluster_intervals_and_missing(self):
        rows = self.fixture_logs()
        report = evaluate(rows,{a:1/6 for a in ACTIONS})
        for metric in ('ips','snips','doubly_robust'):
            self.assertAlmostEqual(report[metric],.7,places=10)
        self.assertAlmostEqual(report['ess'],60)
        self.assertIsNotNone(report['cluster_bootstrap_95'])
        rows[0]['reward']=None
        self.assertEqual(evaluate(rows,{a:1/6 for a in ACTIONS})['missing_rewards'],1)

    def test_ope_support_duplicates_language_and_one_learner(self):
        rows = self.fixture_logs()
        rows[0]['behavior'] = {a:float(a==rows[0]['action']) for a in ACTIONS}
        self.assertIsNone(evaluate(rows,{a:1/6 for a in ACTIONS})['ips'])
        rows = self.fixture_logs()
        with self.assertRaises(ValueError): evaluate(rows+[rows[0]],{a:1/6 for a in ACTIONS})
        rows[0]['language']='el'
        with self.assertRaises(ValueError): evaluate(rows,{a:1/6 for a in ACTIONS})
        rows=self.fixture_logs()
        for r in rows: r['participant']='only-one'
        self.assertIsNone(evaluate(rows,{a:1/6 for a in ACTIONS})['doubly_robust'])

    def test_frozen_policy_comparison_rejects_learner_leakage(self):
        rows=self.fixture_logs()
        with self.assertRaises(ValueError): compare_policies(rows,rows)
        train_rows=[{**r,'participant':'train-'+r['participant']} for r in rows]
        reports=compare_policies(train_rows,rows)
        self.assertEqual(set(reports),{'fixed','epsilon','linucb','provenance'})
        self.assertAlmostEqual(reports['fixed']['ips'],.7)

    def test_schema_one_migrates_without_erasing_sessions(self):
        import sqlite3
        row=self.create()
        _engine(self.path).dispose(); _engine.cache_clear()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA user_version=1')
        self.assertEqual(self.client.get('/api/sessions/'+row['id']).json()['id'],row['id'])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],2)

    def test_calibration_requires_independent_participant_support(self):
        from calibration import metrics
        rows=[{'features':[0.]*9,'label':1,'participant':'one-person'} for _ in range(100)]
        result=metrics(rows,[0.]*10,0)
        self.assertEqual(result['precision'],1.)
        self.assertLess(result['participant_all_correct_lower_95'],.8)
        self.assertEqual(result['accepted_participants'],1)

    def test_frozen_pilot_source_matches_enrolled_configuration(self):
        from pilot_compat import verify_snapshot,FROZEN_HASH,FROZEN,needs_frozen
        import hashlib
        import sqlite3
        import subprocess
        verify_snapshot()
        names=('policy.py','scoring.py','exercises.py','speech.py','sessions.py','pilot_runtime.py')
        digest=hashlib.sha256(b'\0'.join((FROZEN/'backend'/name).read_bytes() for name in names)).hexdigest()
        self.assertEqual(digest,FROZEN_HASH)
        path=Path(self.folder.name)/'registry.sqlite3'
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE participants(config TEXT)')
            db.execute('INSERT INTO participants VALUES (?)',(json.dumps({'implementation_sha256':FROZEN_HASH}),))
            db.commit()
        self.assertTrue(needs_frozen(path))
        result=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'pilot_compat.py'),'--help'],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('enroll',result.stdout)

    def test_calibration_label_builder_counts_missed_actual_events(self):
        from calibration_data import prepare
        import hashlib
        folder=Path(self.folder.name)
        (folder/'audio.wav').write_bytes(b'test-only')
        item={'id':'fixture','participant':'fixture-adult','language':'en','partition':'train',
              'audio':'audio.wav','audio_sha256':hashlib.sha256(b'test-only').hexdigest(),
              'reference':'one two three','human_transcript':'one four three','reviewer':'fixture-reviewer',
              'reviewed':True,'authorized_for_calibration':True}
        result={'text':'one two three','processing_seconds':1,'audio_seconds':1,'warnings':[]}
        with patch('calibration_data.configure_model'):
            rows,observations=prepare([item],folder,lambda data,lang:result)
        self.assertEqual(len(rows),2)  # two routing labels; no proposed differences
        self.assertTrue(all(r['label']==0 for r in rows))
        self.assertTrue(all(r['missed_events']==1 for r in observations))
        from calibration import feedback_report
        for r in observations: r['partition']='test'
        for r in rows: r['partition']='test'
        report=feedback_report(rows,observations,train([]))
        self.assertEqual(report['en:small']['false_negatives'],1)
        self.assertEqual(report['en:small']['recall'],0)

    def test_calibration_trains_and_validates_on_disjoint_synthetic_people(self):
        rows=[]
        for partition in ('train','calibration','test'):
            for i in range(40):
                positive=i%2
                rows.append({'id':f'{partition}-{i}','participant':f'{partition}-person-{i}',
                    'audio_sha256':f'{partition}-audio-{i}','language':'en','kind':'routing','profile':'small',
                    'partition':partition,'signature':signature(),'domain':'consented-adult-reading',
                    'reviewed':True,'authorized_for_calibration':True,'reviewer':'synthetic-fixture',
                    'features':[float(positive)]*9,'label':positive})
        model=train(rows)['models']['en:routing:small']
        self.assertTrue(model['enabled'])
        self.assertEqual(model['test']['accepted_participants'],20)
        self.assertEqual(model['test']['false_positives'],0)

    def test_invalid_artifact_shape_abstains(self):
        Path(os.environ['READLOOPS_CALIBRATION']).write_text('[]',encoding='utf-8')
        self.assertIsNone(load_artifact())

    def test_routing_gate_counts_fallback_cost(self):
        from calibration import routing_report
        observations=[]
        labels=[]
        for i in range(20):
            for profile in ('small','medium'):
                observations.append({'id':str(i),'participant':str(i),'profile':profile,'language':'en','partition':'test',
                    'reference_words':100,'word_errors':0,'failed':False,'warnings':[],
                    'processing_seconds':2 if profile=='small' else 10})
            labels.append({'recording_id':str(i),'profile':'small','language':'en','partition':'test','kind':'routing','features':[0.]*9})
        artifact={'models':{'en:routing:small':{'enabled':True,'weights':[0.]*10,'threshold':.4}}}
        result=routing_report(labels,observations,artifact)['en']
        self.assertTrue(result['enabled'])
        self.assertEqual(result['estimated_cascade_p95_seconds'],2)
        artifact={'models':{'en:routing:small':{'enabled':True,'weights':[0.]*10,'threshold':.6}}}
        result=routing_report(labels,observations,artifact)['en']
        self.assertFalse(result['enabled'])
        self.assertEqual(result['estimated_cascade_p95_seconds'],12)
        self.assertFalse(artifact['models']['en:routing:small']['enabled'])

    def test_starting_exercise_cancels_pending_inference(self):
        row=self.audio(self.create())
        job=self.job(row)
        self.assign(row)
        self.assertEqual(self.client.get('/api/jobs/'+job['id']).json()['state'],'cancelled')

    def test_calibration_abstains_without_evidence(self):
        result = {'model':'Systran/faster-whisper-medium','text':'hello'}
        self.assertIsNone(assess(result,'el','feedback')['score'])
        self.assertTrue(all(not v['enabled'] for v in train([])['models'].values()))
        Path(os.environ['READLOOPS_CALIBRATION']).write_text('{broken',encoding='utf-8')
        self.assertIsNone(load_artifact())

    def test_calibration_rejects_leakage_and_assumed_labels(self):
        row = {'id':'1','partition':'train','language':'en','kind':'routing','profile':'small','signature':signature(),
               'domain':'consented-adult-reading','reviewed':True,'authorized_for_calibration':True,'reviewer':'reviewer-fixture',
               'label':1,'features':[0.]*9,'participant':'same-person','audio_sha256':'same-audio'}
        with self.assertRaises(ValueError): train([row,{**row,'id':'2','partition':'test'}])
        with self.assertRaises(ValueError): train([{**row,'reviewed':False}])

    def test_router_defaults_medium_and_cascades_only_when_valid(self):
        import routing
        result = {'text':'test','model':'Systran/faster-whisper-medium','language':'en','processing_seconds':1,'warnings':[]}
        with patch('routing.speech.configure_model') as configure,patch('routing.speech.transcribe',return_value=result):
            self.assertFalse(routing.transcribe(b'a','en')['routing']['used_cascade'])
            configure.assert_called_once_with('medium')
        artifact={'models':{'en:routing:small':{'enabled':True}}}
        config={'pilot':False,'version':'test'}
        with patch('routing.load_artifact',return_value=artifact),patch('routing.configuration',return_value=config),patch('routing.assess',return_value={'accepted':False,'score':.2}),patch('routing.speech.configure_model') as configure,patch('routing.speech.transcribe',return_value=result):
            out=routing.transcribe(b'a','en',config)
            self.assertEqual([c.args[0] for c in configure.call_args_list],['small','medium'])
            self.assertEqual(len(out['routing']['attempts']),2)


if __name__=='__main__': unittest.main()
