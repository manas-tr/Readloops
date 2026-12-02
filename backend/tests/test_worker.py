"""Supervisor failure paths use fake processes; actual process recovery has its own smoke test."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from database import ReadingSession,Recording,InferenceJob,WorkerLease,transaction,_engine
from jobs import Supervisor,enqueue,claim,get_job,publish


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=str(Path(self.folder.name)/'worker.sqlite3')
        self.env=patch.dict(os.environ,{'READLOOPS_DB':self.path,'READLOOPS_PILOT_ID':''})
        self.env.start()
        identifier=str(uuid4())
        with transaction() as db:
            db.add(ReadingSession(id=identifier,passage_id='en-practice-bookshop',language='en',split='practice'))
            db.flush()
            db.add(Recording(session_id=identifier,content_type='audio/wav',data=b'test-only'))
        self.job=enqueue(identifier)

    def tearDown(self):
        _engine(self.path).dispose();_engine.cache_clear();self.env.stop();self.folder.cleanup()

    def test_publish_rejects_expired_lease(self):
        identifier,token=claim('fixture')
        with transaction() as db:
            job=db.get(InferenceJob,identifier);job.lease_until=0;db.add(job)
        self.assertFalse(publish(identifier,token,{'text':'late'}))

    def test_completed_job_survives_database_reopen(self):
        identifier,token=claim('fixture')
        self.assertTrue(publish(identifier,token,{'text':'saved','language':'en'}))
        _engine(self.path).dispose();_engine.cache_clear()
        self.assertEqual(get_job(identifier)['result']['text'],'saved')

    def test_timeout_terminates_process_and_fails_job(self):
        worker=Supervisor()
        class FakeProcess:
            alive=True
            def start(self): pass
            def is_alive(self): return self.alive
            def terminate(self): self.alive=False;worker.stop_event.set()
            def join(self,timeout=None): pass
        process=FakeProcess()
        with patch('jobs.multiprocessing.get_context') as context,patch('jobs.MAX_SECONDS',-1):
            context.return_value.Process.return_value=process
            worker.run()
        result=get_job(self.job['id'])
        self.assertEqual(result['state'],'failed')
        self.assertIn('five minutes',result['error'])
        self.assertFalse(process.alive)
