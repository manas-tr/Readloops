import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4
from unittest.mock import patch
import wave
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from database import _engine
from content import BY_ID
from pilot_store import enroll, get_participant, participant_path, plan_for, withdraw, registry, save_feedback
from pilot_analysis import build_report, export_review, feedback_counts, reviewed_records, read_database


def fixture_audio():
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as output:
        output.setnchannels(1); output.setsampwidth(2); output.setframerate(16000)
        output.writeframes(b'\x01\x00' * 16000)
    return buffer.getvalue()


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {'READLOOPS_PILOT_ROOT': str(self.root), 'READLOOPS_PILOT_ID': '', 'READLOOPS_DB': str(self.root / 'personal.sqlite3')})
        self.env.start()
        self.paths = []
        self.client = TestClient(app)

    def tearDown(self):
        for path in self.paths:
            if path.exists():
                _engine(str(path)).dispose()
        _engine.cache_clear()
        self.env.stop()
        self.temp.cleanup()

    def person(self, language='en'):
        person = enroll(language, 'Test organiser only', True, True)
        self.paths.append(participant_path(person['id']))
        return person

    def activate(self, person):
        os.environ['READLOOPS_PILOT_ID'] = person['id']
        os.environ['READLOOPS_DB'] = str(participant_path(person['id']))

    def create(self, person, step):
        return self.client.post('/api/sessions', json={'id': step['session_id'], 'passage_id': step['passage_id'], 'mode': person['arm']})

    def complete(self, person, step):
        created = self.create(person, step)
        self.assertEqual(created.status_code, 200, created.text)
        row = created.json()
        uploaded = self.client.put(f"/api/sessions/{row['id']}/audio", content=fixture_audio(), headers={'Content-Type': 'audio/wav', 'If-Match': str(row['revision'])})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        row = uploaded.json()
        text = BY_ID[step['passage_id']]['text']
        from jobs import claim, publish
        queued = self.client.post(f"/api/sessions/{row['id']}/jobs")
        self.assertEqual(queued.status_code, 202)
        identifier, token = claim('pilot-test-worker')
        self.assertTrue(publish(identifier, token, {'text': text, 'language': person['language'], 'model': 'synthetic-test-only'}))
        body = {'revision': row['revision'], 'write_id': str(uuid4()), 'draft': {**row['draft'], 'step': 1, 'source': 'speech', 'transcript': text, 'transcript_reviewed': True, 'compared': True}}
        self.assertEqual(self.client.put(f"/api/sessions/{row['id']}", json=body).status_code, 200)
        assigned = self.client.post(f"/api/sessions/{row['id']}/exercise")
        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.assertEqual(assigned.json()['decision']['policy'], 'fixed' if step['stage'] != 'practice' else person['arm'])
        self.client.post(f"/api/sessions/{row['id']}/answer", json={'choice': 0})
        self.assertEqual(self.client.post(f"/api/sessions/{row['id']}/finish").status_code, 200)

    def test_explicit_consent_and_stratified_block_balance(self):
        for adult, consent in [(False, True), (True, False)]:
            with self.assertRaises(ValueError):
                enroll('en', 'test', adult, consent)
        for language in ('en', 'el'):
            people = [self.person(language) for _ in range(4)]
            self.assertEqual({(p['arm'], p['form_order']) for p in people}, {('fixed', 0), ('fixed', 1), ('adaptive', 0), ('adaptive', 1)})

    def test_order_language_policy_and_review_are_enforced(self):
        person = self.person('el')
        self.activate(person)
        plan = plan_for(person)
        self.assertEqual(self.create(person, plan[-1]).status_code, 409)
        self.assertEqual(self.client.get('/api/passages/' + plan[-1]['passage_id']).status_code, 409)
        self.assertEqual(self.create(person, plan[0]).status_code, 200)
        self.assertEqual(self.client.post(f"/api/sessions/{plan[0]['session_id']}/exercise").status_code, 422)
        bad = self.client.post('/api/sessions', json={'id': str(uuid4()), 'passage_id': plan[0]['passage_id'], 'mode': 'comparison'})
        self.assertEqual(bad.status_code, 409)
        self.assertEqual(self.client.delete(f"/api/sessions/{plan[0]['session_id']}").status_code, 409)

    def test_profiles_and_exposure_are_isolated(self):
        first, second = self.person(), self.person()
        self.activate(first)
        step = plan_for(first)[0]
        self.assertEqual(self.create(first, step).status_code, 200)
        self.activate(second)
        self.assertEqual(self.client.get(f"/api/sessions/{step['session_id']}").status_code, 404)
        self.assertEqual(self.client.get('/api/sessions?language=en').json(), [])
        self.assertEqual(self.create(second, plan_for(second)[0]).status_code, 200)

    def test_complete_sequence_blinded_review_and_real_report_for_each_language(self):
        for language in ('en', 'el'):
            person = self.person(language)
            self.activate(person)
            for step in plan_for(person):
                self.complete(person, step)
            status = self.client.get('/api/health').json()['pilot']
            self.assertEqual(status['completed'], 8)
            self.assertIsNone(status['next'])
            path = export_review(person['id'])
            review = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(len(review['records']), 8)
            self.assertNotIn('arm', review)
            for row in review['records']:
                self.assertIsNone(row['human_transcript'])
                self.assertNotIn('machine_transcript', row)
                self.assertNotIn('stage', row)
                row.update({'human_transcript': row['reference'], 'audibility': 'clear', 'reviewer_code': 'unit-test-only', 'checked_again': True})
            path.write_text(json.dumps(review, ensure_ascii=False), encoding='utf-8')
            report = build_report()
            arm = next(row for row in next(item for item in report['languages'] if item['language'] == language)['arms'] if row['arm'] == person['arm'])
            self.assertEqual(arm['paired_human_reviews'], 1)
            self.assertEqual(arm['mean_reduction'], 0)
            self.assertIsNone(arm['raw_asr_suggestion_precision'])
            self.assertNotIn(person['id'], json.dumps(report))

    def test_empty_and_missing_data_are_not_perfect_results(self):
        report = build_report()
        self.assertEqual(report['status'], 'No participants enrolled')
        self.assertIsNone(report['languages'][0]['arms'][0]['mean_reduction'])
        person = self.person()
        report = build_report()
        arm = next(row for row in report['languages'][0]['arms'] if row['arm'] == person['arm'])
        self.assertEqual(arm['missing_review_pairs'], 1)
        self.assertEqual(arm['paired_human_reviews'], 0)
        self.assertIsNone(arm['raw_asr_suggestion_recall'])

    def test_withdrawal_revokes_running_backend_and_erases_only_its_files(self):
        person, other = self.person(), self.person()
        self.activate(person)
        self.complete(person, plan_for(person)[0])
        review = export_review(person['id'])
        _engine(str(participant_path(person['id']))).dispose()
        result = withdraw(person['id'])
        self.assertTrue(result['withdrawn'])
        self.assertFalse(review.exists())
        self.assertFalse(participant_path(person['id']).exists())
        self.assertEqual(self.client.get('/api/sessions?language=en').status_code, 409)
        self.assertEqual(get_participant(other['id'])['status'], 'active')

    def test_configuration_drift_blocks_pilot(self):
        person = self.person()
        self.activate(person)
        with patch('pilot_runtime.runtime_config', return_value={'protocol': 'changed'}):
            self.assertEqual(self.client.get('/api/health').status_code, 409)

    def test_feedback_counts_repeated_insertions_and_false_suggestions(self):
        self.assertEqual(feedback_counts('a b', 'a x x b', 'a x b', 'en'), {'true_positive': 1, 'false_positive': 1, 'false_negative': 0})
        self.assertEqual(feedback_counts('a b c', 'a z c', 'a b', 'en'), {'true_positive': 0, 'false_positive': 1, 'false_negative': 1})

    def test_optional_usability_and_withdrawal_exclusion(self):
        person = self.person()
        save_feedback(person['id'], 4, None, ['transcription'])
        arm = next(row for row in build_report()['languages'][0]['arms'] if row['arm'] == person['arm'])
        self.assertEqual(arm['mean_ease_1_to_5'], 4)
        self.assertEqual(arm['would_use_again_answered'], 0)
        self.assertEqual(arm['problem_categories'], {'transcription': 1})
        withdraw(person['id'])
        arm = next(row for row in build_report()['languages'][0]['arms'] if row['arm'] == person['arm'])
        self.assertEqual(arm['usability_respondents'], 0)
        self.assertIsNone(arm['mean_ease_1_to_5'])

    def test_review_checksum_mismatch_is_explicitly_missing(self):
        person = self.person()
        self.activate(person)
        self.complete(person, plan_for(person)[0])
        path = export_review(person['id'])
        data = json.loads(path.read_text())
        data['records'][0].update({'audio_sha256': 'wrong', 'human_transcript': 'invented', 'audibility': 'clear', 'reviewer_code': 'test', 'checked_again': True})
        path.write_text(json.dumps(data), encoding='utf-8')
        _, audio, _ = read_database(person)
        reviews, issues = reviewed_records(person, audio)
        self.assertEqual(reviews, {})
        self.assertTrue(issues)

    def test_cohort_configuration_cannot_change_between_enrolments(self):
        self.person()
        with patch('pilot_store.runtime_config', return_value={'protocol': 'other'}), self.assertRaises(ValueError):
            self.person()


if __name__ == '__main__':
    unittest.main()
