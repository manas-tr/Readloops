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


class SpeechError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def model_status():
    return {"ready": all((MODEL_DIR / name).is_file() for name in REQUIRED_FILES), "loaded": _model is not None, "model": MODEL_ID, "revision": MODEL_REVISION, "device": "cpu", "compute_type": "int8", "max_seconds": MAX_SECONDS}


def decode_bounded(data):
    """Decode in bounded chunks, rejecting long/corrupt files before inference."""
    import av
    import numpy as np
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
    if not np.isfinite(audio).all() or float(np.sqrt(np.mean(audio ** 2))) < 0.001:
        raise SpeechError("No clear audio was found. Check the microphone and try again.")
    return audio


def transcribe(data, language):
    """Serialize CPU work; the selected language is explicit and no passage is prompted."""
    global _model
    if not _lock.acquire(blocking=False):
        raise SpeechError("Another recording is being transcribed. Please try again shortly.", 409)
    try:
        if not model_status()["ready"]:
            raise SpeechError("The local model is missing. Run backend/download_model.py, then retry.", 503)
        audio = decode_bounded(data)
        from faster_whisper import WhisperModel
        started = perf_counter()
        if _model is None:
            _model = WhisperModel(str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2), num_workers=1, local_files_only=True)
        segments, _ = _model.transcribe(audio, language=language, task="transcribe", beam_size=5, vad_filter=True, condition_on_previous_text=False, word_timestamps=False)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise SpeechError("No speech was detected. Listen to the recording and try again.")
        return {"text": text, "language": language, "audio_seconds": round(len(audio) / SAMPLE_RATE, 2), "processing_seconds": round(perf_counter() - started, 2), "model": MODEL_ID, "notice": "Check this transcript against your recording before comparing words."}
    except SpeechError:
        raise
    except Exception as exc:
        raise SpeechError("Local transcription failed. You can retry or continue with a typed transcript. Check the model installation and available memory.", 503) from exc
    finally:
        _lock.release()
