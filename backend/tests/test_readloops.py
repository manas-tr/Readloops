import io
import sys
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from content import PASSAGES
from scoring import align
from evaluate import evaluate
from speech import decode_bounded, SpeechError, _lock, transcribe


def wav(seconds, value=0):
    output = io.BytesIO()
    with wave.open(output, 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(int(value).to_bytes(2, 'little', signed=True) * int(seconds * 16000))
    return output.getvalue()


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_all_passages_complete_manual_flow(self):
        for passage in PASSAGES:
            with self.subTest(passage=passage['id']):
                reading = self.client.get(f"/api/passages/{passage['id']}").json()
                self.assertNotIn('answer', reading['exercise'])
                comparison = self.client.post('/api/compare', json={'passage_id': passage['id'], 'transcript': passage['text']})
                self.assertEqual(comparison.status_code, 200)
                self.assertEqual(comparison.json()['word_difference_rate'], 0)
                exercise = self.client.post('/api/exercise', json={'passage_id': passage['id'], 'choice': passage['exercise']['answer']})
                self.assertTrue(exercise.json()['correct'])
                incorrect = self.client.post('/api/exercise', json={'passage_id': passage['id'], 'choice': (passage['exercise']['answer'] + 1) % 3})
                self.assertFalse(incorrect.json()['correct'])

    def test_language_and_evaluation_isolation(self):
        identifiers = []
        for language in ('en', 'el'):
            for split in ('practice', 'evaluation'):
                rows = self.client.get(f'/api/passages?language={language}&split={split}').json()
                self.assertEqual(len(rows), 2)
                self.assertTrue(all(row['language'] == language and row['split'] == split for row in rows))
                self.assertTrue(all('text' not in row for row in rows))
                identifiers.extend(row['id'] for row in rows)
        self.assertEqual(len(identifiers), len(set(identifiers)))

    def test_validation(self):
        self.assertEqual(self.client.get('/api/passages?language=fr').status_code, 422)
        self.assertEqual(self.client.get('/api/passages/missing').status_code, 404)
        for text in ('', '   ', '!!!', 'word ' * 501):
            self.assertEqual(self.client.post('/api/compare', json={'passage_id': PASSAGES[0]['id'], 'transcript': text}).status_code, 422)
        self.assertEqual(self.client.post('/api/exercise', json={'passage_id': PASSAGES[0]['id'], 'choice': 99}).status_code, 422)

    def test_transcription_errors_and_language(self):
        self.assertEqual(self.client.post('/api/transcribe?language=en', content=b'').status_code, 422)
        self.assertEqual(self.client.post('/api/transcribe?language=fr', content=b'audio').status_code, 422)
        with patch('main.MAX_BYTES', 3):
            self.assertEqual(self.client.post('/api/transcribe?language=en', content=b'1234').status_code, 413)
        with patch('main.transcribe', side_effect=SpeechError('Model missing', 503)):
            self.assertEqual(self.client.post('/api/transcribe?language=el', content=b'audio').status_code, 503)
        for language in ('en', 'el'):
            with patch('main.transcribe', return_value={'text': 'test', 'language': language}) as infer:
                response = self.client.post(f'/api/transcribe?language={language}', content=b'audio')
                self.assertEqual(response.status_code, 200)
                infer.assert_called_once_with(b'audio', language)


class ScoringTests(unittest.TestCase):
    def test_separate_language_regressions(self):
        for language in ('en', 'el'):
            with self.subTest(language=language):
                self.assertEqual(evaluate(language)['failures'], [])

    def test_insertions_can_exceed_one_hundred_percent(self):
        self.assertEqual(align('one', 'one two three four', 'en')['word_difference_rate'], 3)

    def test_alignment_positions_and_order(self):
        rows = align('a b c', 'a x c d', 'en')['differences']
        self.assertEqual([(row['kind'], row['reference_index'], row['transcript_index']) for row in rows], [('changed', 1, 1), ('added', None, 3)])


class AudioTests(unittest.TestCase):
    def test_corrupt_short_and_silent_audio(self):
        for data in (b'not audio', wav(.1, 100), wav(1)):
            with self.subTest(size=len(data)), self.assertRaises(SpeechError):
                decode_bounded(data)

    def test_duration_guard(self):
        with patch('speech.MAX_SECONDS', 1), self.assertRaisesRegex(SpeechError, 'two minutes'):
            decode_bounded(wav(2, 3000))

    def test_valid_pcm_decodes(self):
        audio = decode_bounded(wav(1, 3000))
        self.assertEqual(len(audio), 16000)

    def test_busy_is_retryable(self):
        _lock.acquire()
        try:
            with self.assertRaises(SpeechError) as context:
                transcribe(b'audio', 'en')
            self.assertEqual(context.exception.status, 409)
        finally:
            _lock.release()


if __name__ == '__main__':
    unittest.main()
