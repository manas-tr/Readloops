import io
import sys
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app
from content import PASSAGES
import speech


def quiet_wav():
    samples = (10 * np.sin(np.arange(16000) * 2 * np.pi * 300 / 16000)).astype('<i2')
    output = io.BytesIO()
    with wave.open(output, 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(samples.tobytes())
    return output.getvalue()


class ReliabilityTests(unittest.TestCase):
    def test_quiet_signal_is_not_rejected_by_whole_recording_rms(self):
        original = speech.decode_bounded(quiet_wav())
        self.assertLess(float(np.sqrt(np.mean(original ** 2))), .001)
        prepared, warnings, gain = speech.prepare_audio(original)
        self.assertGreater(gain, 1)
        self.assertLessEqual(gain, 100)
        self.assertLessEqual(np.max(np.abs(prepared)), 1)
        self.assertEqual(prepared.size, original.size)
        self.assertTrue(warnings)

    def test_constant_signal_is_not_amplified_into_speech(self):
        with self.assertRaises(speech.SpeechError):
            speech.prepare_audio(np.full(16000, .05, dtype=np.float32))

    def test_inference_rejects_empty_vad_output_and_never_prompts_the_passage(self):
        class Model:
            options = None
            def transcribe(self, audio, **options):
                self.options = options
                return iter([]), None
        model = Model()
        fake = types.SimpleNamespace(WhisperModel=lambda *args, **kwargs: model)
        with patch.dict(sys.modules, {'faster_whisper': fake}), patch.object(speech, '_model', model), patch.object(speech, 'model_status', return_value={'ready': True}):
            with self.assertRaisesRegex(speech.SpeechError, 'No speech'):
                speech.transcribe(quiet_wav(), 'el')
        self.assertTrue(model.options['vad_filter'])
        self.assertEqual(model.options['language'], 'el')
        self.assertNotIn('initial_prompt', model.options)
        self.assertNotIn('hotwords', model.options)

    def test_uncertain_output_requests_review_without_diagnosing_reader(self):
        segment = types.SimpleNamespace(text='some words', avg_logprob=-1.3, no_speech_prob=.1, compression_ratio=1)
        model = types.SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([segment]), None))
        with patch.dict(sys.modules, {'faster_whisper': types.SimpleNamespace(WhisperModel=None)}), patch.object(speech, '_model', model), patch.object(speech, 'model_status', return_value={'ready': True}):
            result = speech.transcribe(quiet_wav(), 'en')
        self.assertTrue(result['review_required'])
        self.assertTrue(any('unreliable' in warning for warning in result['warnings']))
        self.assertNotIn('pronunciation_score', result)

    def test_compare_endpoint_requires_review_for_both_speech_languages(self):
        client = TestClient(app)
        for language in ('en', 'el'):
            passage = next(row for row in PASSAGES if row['language'] == language)
            body = {'passage_id': passage['id'], 'transcript': passage['text'], 'source': 'speech'}
            self.assertEqual(client.post('/api/compare', json=body).status_code, 422)
            body['transcript_reviewed'] = True
            self.assertEqual(client.post('/api/compare', json=body).json()['word_difference_rate'], 0)


if __name__ == '__main__':
    unittest.main()
