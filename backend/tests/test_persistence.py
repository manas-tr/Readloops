import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from uuid import uuid4
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from content import BY_ID
from database import _engine
from exercises import exercise_for
from policy import distribution, select_exercise


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / 'test.sqlite3')
        self.env = patch.dict(os.environ, {'READLOOPS_DB': self.path})
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        _engine(self.path).dispose()
        _engine.cache_clear()
        self.env.stop()
        self.folder.cleanup()

    def create(self, passage='en-practice-bookshop', mode='fixed'):
        response = self.client.post('/api/sessions', json={'id': str(uuid4()), 'passage_id': passage, 'mode': mode})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save(self, row, **changes):
        draft = {**row['draft'], **changes}
        body = {'revision': row['revision'], 'write_id': str(uuid4()), 'draft': draft}
        response = self.client.put(f"/api/sessions/{row['id']}", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), body

    def test_restart_draft_audio_and_exposure(self):
        row = self.create('el-eval-library')
        response = self.client.put(f"/api/sessions/{row['id']}/audio", content=b'local-test-audio', headers={'Content-Type': 'audio/webm', 'If-Match': str(row['revision'])})
        self.assertEqual(response.status_code, 200)
        row, _ = self.save(response.json(), step=1, transcript='Η Ελένη διαβάζει.')
        _engine(self.path).dispose(); _engine.cache_clear()
        recovered = self.client.get(f"/api/sessions/{row['id']}").json()
        self.assertEqual(recovered['draft']['transcript'], 'Η Ελένη διαβάζει.')
        self.assertTrue(recovered['has_audio'])
        self.assertEqual(self.client.get(f"/api/sessions/{row['id']}/audio").content, b'local-test-audio')
        duplicate = self.client.post('/api/sessions', json={'id': str(uuid4()), 'passage_id': 'el-eval-library'})
        self.assertEqual(duplicate.status_code, 409)

    def test_retries_revision_conflict_and_rollback(self):
        row = self.create()
        first, body = self.save(row, transcript='Anna reads.')
        retried = self.client.put(f"/api/sessions/{row['id']}", json=body)
        self.assertEqual(retried.json()['revision'], first['revision'])
        stale = {**body, 'write_id': str(uuid4()), 'draft': {**body['draft'], 'transcript': 'Stale text'}}
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=stale).status_code, 409)
        invalid = {'revision': first['revision'], 'write_id': str(uuid4()), 'draft': {**first['draft'], 'compared': True, 'transcript': '!!!'}}
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=invalid).status_code, 422)
        current = self.client.get(f"/api/sessions/{row['id']}").json()
        self.assertEqual(current['draft']['transcript'], 'Anna reads.')

    def test_fixed_rule_and_idempotent_answer_completion(self):
        row = self.create(mode='comparison')
        text = BY_ID[row['passage_id']]['text'].replace('small ', '')
        row, _ = self.save(row, step=1, transcript=text, compared=True)
        with patch('sessions.select_exercise', wraps=select_exercise) as choose:
            assigned = self.client.post(f"/api/sessions/{row['id']}/exercise").json()
            again = self.client.post(f"/api/sessions/{row['id']}/exercise").json()
            self.assertEqual(assigned['decision'], again['decision'])
            self.assertEqual(choose.call_count, 1)
        self.assertNotIn('answer', assigned['exercise'])
        answer = exercise_for(row['passage_id'], assigned['decision']['action'])['answer']
        for _ in range(2):
            result = self.client.post(f"/api/sessions/{row['id']}/answer", json={'choice': answer})
            self.assertTrue(result.json()['correct'])
        self.assertEqual(self.client.post(f"/api/sessions/{row['id']}/answer", json={'choice': (answer+1)%3}).status_code, 409)
        for _ in range(2):
            self.assertEqual(self.client.post(f"/api/sessions/{row['id']}/finish").json()['status'], 'completed')
        report = self.client.get('/api/policy-report?language=en').json()
        self.assertEqual(sum(arm['answered'] for arm in report['arms']), 1)
        self.assertEqual(sum(arm['completed'] for arm in report['arms']), 1)
        self.assertEqual(sum(arm['answered'] for arm in self.client.get('/api/policy-report?language=el').json()['arms']), 0)

    def test_fixed_omission_baseline(self):
        row = self.create()
        row, _ = self.save(row, transcript=BY_ID[row['passage_id']]['text'].replace('small ', ''), compared=True)
        self.assertEqual(self.client.post(f"/api/sessions/{row['id']}/exercise").json()['decision']['action'], 'cloze')

    def test_holdout_and_language_never_train_other_policy(self):
        en = self.create(mode='adaptive')
        assigned = self.client.post(f"/api/sessions/{en['id']}/exercise").json()
        self.client.post(f"/api/sessions/{en['id']}/answer", json={'choice': 0})
        greek = self.create('el-practice-bookshop', 'adaptive')
        selected = self.client.post(f"/api/sessions/{greek['id']}/exercise").json()
        self.assertTrue(all(values == [0, 0] for values in selected['decision']['counts_before'].values()))
        evaluation = self.create('en-eval-garden', 'adaptive')
        decision = self.client.post(f"/api/sessions/{evaluation['id']}/exercise").json()['decision']
        self.assertEqual(decision['policy'], 'fixed')
        self.assertEqual(decision['action'], 'comprehension')
        self.assertTrue(decision['evaluation'])

    def test_deletion_erases_content_but_preserves_evaluation_exposure(self):
        row = self.create('en-eval-garden')
        row, _ = self.save(row, transcript='private draft')
        self.client.put(f"/api/sessions/{row['id']}/audio", content=b'private audio', headers={'If-Match': str(row['revision'])})
        self.assertEqual(self.client.delete(f"/api/sessions/{row['id']}").status_code, 200)
        recovered = self.client.get(f"/api/sessions/{row['id']}").json()
        self.assertEqual(recovered['draft'], {})
        self.assertFalse(recovered['has_audio'])
        self.assertEqual(self.client.get(f"/api/sessions/{row['id']}/audio").status_code, 404)
        self.assertEqual(self.client.post('/api/sessions', json={'id': str(uuid4()), 'passage_id': row['passage_id']}).status_code, 409)

    def test_backup_is_readable(self):
        self.create()
        result = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'backup.py')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(result.stdout.strip())) as connection:
            self.assertEqual(connection.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(connection.execute('SELECT count(*) FROM readingsession').fetchone()[0], 1)

    def test_speech_comparison_requires_explicit_review_and_cannot_train_unreviewed(self):
        row = self.create()
        body = {'revision': 0, 'write_id': str(uuid4()), 'draft': {**row['draft'], 'source': 'speech', 'transcript': 'Anna reads.', 'compared': True}}
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=body).status_code, 422)
        self.assertEqual(self.client.get(f"/api/sessions/{row['id']}").json()['revision'], 0)
        body['draft']['transcript_reviewed'] = True
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=body).status_code, 200)

    def test_write_id_reuse_with_changed_words_is_rejected(self):
        row = self.create()
        _, body = self.save(row, transcript='Original')
        body['draft']['transcript'] = 'Overwritten'
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=body).status_code, 409)
        self.assertEqual(self.client.get(f"/api/sessions/{row['id']}").json()['draft']['transcript'], 'Original')

    def test_exercise_snapshot_survives_content_edits_without_leaking_answer(self):
        row = self.create()
        selected = self.client.post(f"/api/sessions/{row['id']}/exercise").json()
        self.assertNotIn('exercise_snapshot', selected['decision'])
        original = exercise_for(row['passage_id'], selected['decision']['action'])
        with patch('sessions.exercise_for', return_value={**original, 'question': 'Changed later', 'answer': (original['answer'] + 1) % 3}):
            loaded = self.client.get(f"/api/sessions/{row['id']}").json()
            self.assertEqual(loaded['exercise']['question'], original['question'])
            answer = self.client.post(f"/api/sessions/{row['id']}/answer", json={'choice': original['answer']})
            self.assertTrue(answer.json()['correct'])

    def test_audio_revision_prevents_stale_overwrite_and_retries_are_idempotent(self):
        row = self.create()
        path = f"/api/sessions/{row['id']}/audio"
        self.assertEqual(self.client.put(path, content=b'one').status_code, 428)
        first = self.client.put(path, content=b'one', headers={'If-Match': '0'}).json()
        self.assertEqual(first['revision'], 1)
        retry = self.client.put(path, content=b'one', headers={'If-Match': '0'}).json()
        self.assertEqual(retry['revision'], 1)
        self.assertEqual(self.client.put(path, content=b'two', headers={'If-Match': '0'}).status_code, 409)
        self.assertEqual(self.client.get(path).content, b'one')
        updated, _ = self.save(first, transcript='old words', source='speech', transcript_reviewed=True)
        self.assertEqual(self.client.put(path, content=b'one', headers={'If-Match': '1'}).status_code, 409)
        replaced = self.client.put(path, content=b'two', headers={'If-Match': str(updated['revision'])}).json()
        self.assertEqual(replaced['draft']['transcript'], '')
        self.assertFalse(replaced['draft']['transcript_reviewed'])

    def test_legacy_unreviewed_exercise_can_finish_without_a_new_word_score(self):
        row = self.create()
        row, _ = self.save(row, transcript='Anna reads.', source='speech', compared=True, transcript_reviewed=True)
        self.client.post(f"/api/sessions/{row['id']}/exercise")
        self.client.post(f"/api/sessions/{row['id']}/answer", json={'choice': 0})
        with closing(sqlite3.connect(self.path)) as connection:
            draft = json.loads(connection.execute('SELECT draft FROM readingsession WHERE id=?', (row['id'],)).fetchone()[0])
            del draft['transcript_reviewed']
            connection.execute('UPDATE readingsession SET draft=? WHERE id=?', (json.dumps(draft), row['id']))
            connection.commit()
        response = self.client.post(f"/api/sessions/{row['id']}/finish")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['result']['word_difference_rate'])


class PolicyTests(unittest.TestCase):
    def test_context_changes_distribution_and_exploration_support(self):
        history = [({'policy': 'adaptive', 'context': 'many-suggestions', 'action': 'order'}, {'correct': True}) for _ in range(20)]
        many, _ = distribution(history, 'many-suggestions')
        empty, _ = distribution(history, 'self-review')
        self.assertGreater(many['order'], many['cloze'])
        self.assertEqual(len(set(empty.values())), 1)
        self.assertAlmostEqual(sum(many.values()), 1)
        self.assertTrue(all(value > 0 for value in many.values()))

    def test_randomized_arm_probability_is_logged(self):
        policies = set()
        rng = random.Random(9)
        for _ in range(100):
            choice = select_exercise('comparison', 'el', {}, None, [], rng=rng)
            self.assertEqual(choice['arm_probability'], .5)
            self.assertEqual(choice['action_probability'], choice['probabilities'][choice['action']])
            policies.add(choice['policy'])
        self.assertEqual(policies, {'fixed', 'adaptive'})
