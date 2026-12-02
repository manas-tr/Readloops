import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from database import _engine,transaction,ReadingSession,InferenceJob,WorkerLease
from prometheus_client.parser import text_string_to_metric_families
from telemetry import OperationalCollector,percentile


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=str(Path(self.folder.name)/'metrics.sqlite3')
        self.env=patch.dict(os.environ,{'READLOOPS_DB':self.path,'READLOOPS_PILOT_ID':''})
        self.env.start()
        self.client=TestClient(app)

    def tearDown(self):
        _engine(self.path).dispose();_engine.cache_clear();self.env.stop();self.folder.cleanup()

    def scrape(self):
        response=self.client.get('/metrics')
        self.assertEqual(response.status_code,200)
        self.assertIn('text/plain',response.headers['content-type'])
        return response.text,{s.name+json.dumps(s.labels,sort_keys=True):s.value for f in text_string_to_metric_families(response.text) for s in f.samples}

    def test_exporter_no_data_has_zero_counts_not_fake_latency(self):
        output,_=self.scrape()
        self.assertIn('readloops_metrics_collection_success 1.0',output)
        self.assertIn('readloops_jobs{language="en",state="queued"} 0.0',output)
        self.assertNotIn('readloops_inference_latency_seconds{',output)

    def test_labels_never_contain_ids_queries_or_transcripts(self):
        token='private-fixture-'+str(uuid4())
        self.client.get('/api/sessions/'+token,params={'transcript':token})
        self.client.get('/api/unknown/'+token)
        output,_=self.scrape()
        self.assertNotIn(token,output)
        self.assertIn('route="/api/sessions/{identifier}"',output)
        self.assertIn('route="unmatched"',output)

    def test_persisted_job_snapshot_and_latency_survive_reopen(self):
        identifier=str(uuid4())
        with transaction() as db:
            db.add(ReadingSession(id=identifier,passage_id='el-practice-bookshop',language='el',split='practice'))
            db.flush()
            db.add(InferenceJob(id=str(uuid4()),session_id=identifier,fingerprint='fixture',audio_sha256='private-hash',config='{}',state='completed',attempts=2,
                result=json.dumps({'text':'PRIVATE SPOKEN WORDS','processing_seconds':5,'queue_seconds':1,'end_to_end_seconds':7})))
            db.add(WorkerLease(lease_until=9999999999))
        _engine(self.path).dispose();_engine.cache_clear()
        output,_=self.scrape()
        self.assertNotIn(identifier,output);self.assertNotIn('PRIVATE SPOKEN WORDS',output);self.assertNotIn('private-hash',output)
        self.assertIn('readloops_worker_up 1.0',output)
        self.assertIn('readloops_job_retries{language="el"} 1.0',output)
        self.assertIn('readloops_inference_latency_seconds{language="el",phase="end_to_end",quantile="0.95"} 7.0',output)

    def test_collection_failure_is_distinct_from_empty_data(self):
        with patch('telemetry.engine',side_effect=RuntimeError('private database detail')):
            families=list(OperationalCollector().collect())
        self.assertEqual(families[-1].samples[0].value,0)
        self.assertNotIn('private',str(families))

    def test_percentile_interpolates_and_single_sample_is_defined(self):
        self.assertEqual(percentile([1,3],.5),2)
        self.assertEqual(percentile([7],.95),7)

    def test_scrapes_are_not_counted_as_user_requests(self):
        first,_=self.scrape();second,_=self.scrape()
        self.assertNotIn('route="/metrics"',second)
        self.assertEqual([l for l in first.splitlines() if l.startswith('readloops_http_requests_total')],
                         [l for l in second.splitlines() if l.startswith('readloops_http_requests_total')])
