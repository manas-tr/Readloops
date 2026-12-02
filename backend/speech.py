"""CPU-only local speech recognition. No downloads or external requests at runtime."""
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import perf_counter
import os

MODEL_ID = "Systran/faster-whisper-base"
MODEL_REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "faster-whisper-base"
REQUIRED_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
MAX_BYTES = 12 * 1024 * 1024
MAX_SECONDS = 120
SAMPLE_RATE = 16000
_lock = Lock()
_model = None
_loaded_profile = None
PIPELINE_VERSION = "reviewed-speech-v2"


def configure_model(name):
    """Choose a pinned, installed model. Used before inference, never from user text."""
    global MODEL_ID, MODEL_REVISION, MODEL_DIR, _model, _loaded_profile
    from model_profiles import PROFILES
    if name not in PROFILES:
        raise ValueError("Unknown local model profile.")
    profile = PROFILES[name]
    MODEL_ID, MODEL_REVISION = profile['id'], profile['revision']
    MODEL_DIR = Path(__file__).resolve().parents[1] / 'models' / f'faster-whisper-{name}'
    _model, _loaded_profile = None, None


class SpeechError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def model_status():
    return {"ready": all((MODEL_DIR / name).is_file() for name in REQUIRED_FILES), "loaded": _model is not None, "model": MODEL_ID, "revision": MODEL_REVISION, "device": "cpu", "compute_type": "int8", "max_seconds": MAX_SECONDS, "pipeline": PIPELINE_VERSION}


def decode_bounded(data):
    """Decode in bounded chunks, rejecting long/corrupt files before inference."""
    import av
    import numpy as np
    if not data or len(data) > MAX_BYTES:
        raise SpeechError("Choose audio smaller than 12 MB.", 413 if data else 422)
    chunks = []
    samples = 0
    try:
        with av.open(BytesIO(data)) as container:
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    chunk = converted.to_ndarray().reshape(-1)
                    samples += chunk.size
                    if samples > MAX_SECONDS * SAMPLE_RATE:
                        raise SpeechError("Use a recording of two minutes or less.")
                    chunks.append(chunk)
            for converted in resampler.resample(None):
                chunk = converted.to_ndarray().reshape(-1)
                samples += chunk.size
                if samples > MAX_SECONDS * SAMPLE_RATE:
                    raise SpeechError("Use a recording of two minutes or less.")
                chunks.append(chunk)
    except SpeechError:
        raise
    except Exception as exc:
        raise SpeechError("This audio could not be read. Try recording again or choose a WAV, WebM, MP3, OGG, or M4A file.") from exc
    if samples < SAMPLE_RATE // 2:
        raise SpeechError("The recording is too short. Read for at least half a second.")
    audio = np.concatenate(chunks).astype(np.float32)
    if not np.isfinite(audio).all() or float(np.max(np.abs(audio))) < 1e-7:
        raise SpeechError("No audio was found. Check the microphone and try again.")
    return audio


def prepare_audio(audio):
    """Remove DC and boost quiet signals without clipping; VAD still checks speech.

    A low whole-recording RMS is not evidence of silence. Pauses, microphone gain,
    and floating-point WAV amplitude can all lower it. Never use the passage here.
    """
    import numpy as np
    centred = audio - np.mean(audio)
    peak = float(np.max(np.abs(centred)))
    if peak < 1e-7:
        raise SpeechError("No changing audio signal was found. Check the microphone and try again.")
    rms = float(np.sqrt(np.mean(centred ** 2)))
    gain = min(100.0, 0.9 / peak) if peak < .1 else 1.0
    warnings = []
    if rms < .001:
        warnings.append("The recording is quiet. Its volume was raised for transcription; replay and check the words carefully.")
    if float(np.mean(np.abs(audio) >= .999)) > .01:
        warnings.append("The recording may be distorted. Consider recording again farther from the microphone.")
    return np.ascontiguousarray(centred * gain, dtype=np.float32), warnings, gain


def transcribe(data, language):
    """Serialize CPU work; the selected language is explicit and no passage is prompted."""
    global _model, _loaded_profile
    if language not in {'en', 'el'}:
        raise SpeechError("Choose English or Greek.")
    if not _lock.acquire(blocking=False):
        raise SpeechError("Another recording is being transcribed. Please try again shortly.", 409)
    try:
        if not model_status()["ready"]:
            raise SpeechError(f"The local model is missing. Run backend/download_model.py --profile {MODEL_ID.rsplit('-', 1)[-1]}, then retry.", 503)
        started = perf_counter()
        audio, warnings, gain = prepare_audio(decode_bounded(data))
        from faster_whisper import WhisperModel
        if _model is None:
            _model = WhisperModel(str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2), num_workers=1, local_files_only=True)
            _loaded_profile = MODEL_ID
        segments, _ = _model.transcribe(audio, language=language, task="transcribe", beam_size=5, temperature=0.0, vad_filter=True, condition_on_previous_text=False, word_timestamps=False)
        segments = list(segments)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise SpeechError("No speech was detected. Listen to the recording and try again.")
        if any(segment.avg_logprob < -1.0 or segment.no_speech_prob > .6 or segment.compression_ratio > 2.4 for segment in segments):
            warnings.append("Some words may be unreliable. Check the transcript against the recording or continue without word comparison.")
        return {"quality": {"min_avg_logprob": min(s.avg_logprob for s in segments), "max_no_speech": max(s.no_speech_prob for s in segments), "max_compression": max(s.compression_ratio for s in segments)}, "text": text, "language": language, "audio_seconds": round(len(audio) / SAMPLE_RATE, 2), "processing_seconds": round(perf_counter() - started, 2), "model": MODEL_ID, "pipeline": PIPELINE_VERSION, "warnings": warnings, "input_gain": round(gain, 3), "review_required": True, "notice": "Check this transcript against your recording before comparing words. Model confidence cannot establish a reading or pronunciation mistake."}
    except SpeechError:
        raise
    except Exception as exc:
        raise SpeechError("Local transcription failed. You can retry or continue with a typed transcript. Check the model installation and available memory.", 503) from exc
    finally:
        _lock.release()


from model_profiles import DEFAULT_PROFILE
configure_model(os.environ.get('READLOOPS_MODEL', DEFAULT_PROFILE))
