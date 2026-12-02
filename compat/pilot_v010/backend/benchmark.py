"""Reproducible CPU speech benchmark with separate language reports.

Uses only a frozen public test manifest. Does not use learner sessions or train
the policy. Metrics cover recognition and latency, not pronunciation ability.
"""
import gc
import argparse
import hashlib
import json
import os
import platform
from io import BytesIO
import av
from pathlib import Path
from threading import Event, Thread
from time import perf_counter
from datetime import datetime, timezone
import numpy as np
import psutil

os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
import speech
from scoring import align, tokenize

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'data' / 'benchmarks' / 'fleurs'


def edit_distance(left, right):
    previous = list(range(len(right) + 1))
    for i, first in enumerate(left, 1):
        current = [i]
        for j, second in enumerate(right, 1):
            current.append(min(current[-1]+1, previous[j]+1, previous[j-1]+(first != second)))
        previous = current
    return previous[-1]


def errors(reference, transcript, language):
    words = tokenize(reference, language)
    if tokenize(transcript, language):
        comparison = align(reference, transcript, language)
        counts = comparison['counts']
        word_errors = sum(counts.values())
    else:
        counts = {'skipped': len(words), 'changed': 0, 'added': 0}
        word_errors = len(words)
    expected = ' '.join(word[1] for word in words)
    actual = ' '.join(word[1] for word in tokenize(transcript, language))
    return {'word_errors': word_errors, 'reference_words': len(words), 'character_errors': edit_distance(expected, actual), 'reference_characters': len(expected), 'counts': counts}


def measure(data, language):
    process = psutil.Process()
    peak = [process.memory_info().rss]
    stop = Event()
    def sample():
        while not stop.wait(.02):
            peak[0] = max(peak[0], process.memory_info().rss)
    watcher = Thread(target=sample, daemon=True)
    watcher.start()
    started = perf_counter()
    try:
        result = speech.transcribe(data, language)
        failure = None
    except speech.SpeechError as exc:
        result, failure = {'text': ''}, str(exc)
    elapsed = perf_counter() - started
    stop.set(); watcher.join()
    return result, failure, elapsed, peak[0] / 1024**2


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--partition', choices=['development', 'holdout', 'legacy'], default='holdout')
    parser.add_argument('--profile', choices=['base', 'small', 'medium'])
    parser.add_argument('--baseline', action='store_true', help='Evaluate the preserved original base pipeline.')
    parser.add_argument('--output', default='benchmark-latest.json')
    parser.add_argument('--repetitions', type=int, choices=[1, 2], default=1)
    args = parser.parse_args()
    if Path(args.output).name != args.output or not args.output.endswith('.json'):
        parser.error('Output must be a JSON filename inside reports.')
    if args.baseline:
        import benchmark_baseline as speech
    elif args.profile:
        speech.configure_model(args.profile)
    manifest_path = FOLDER / ('manifest.json' if args.partition == 'legacy' else 'reliability-manifest.json')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    report = {'created_at': datetime.now(timezone.utc).isoformat(), 'dataset': manifest['dataset'], 'dataset_revision': manifest['dataset_revision'], 'license': manifest['license'], 'attribution': manifest['attribution'], 'sampling': manifest['sampling'], 'model': speech.MODEL_ID, 'model_revision': speech.MODEL_REVISION, 'device': 'cpu', 'compute_type': 'int8', 'cpu_threads': min(4, os.cpu_count() or 2), 'hardware': {'processor': platform.processor(), 'os': platform.platform(), 'logical_cpus': psutil.cpu_count(), 'ram_gib': round(psutil.virtual_memory().total / 1024**3, 2)}, 'protocol': 'One model-cold run per language on its first clip, then two warm repetitions per clip. Latency summaries use successful runs only; failed runs are counted separately and retained in accuracy. Timing includes decode and inference, excludes HTTP/browser capture and scoring. WER/CER use the first warm run; failures count as all reference words deleted. Corpus text uses the app normalization. 20 ms process RSS sampling is approximate. No model tuning uses these test clips.', 'languages': [], 'limitations': 'Only five public read-speech clips per language. These are not adult learner recordings and do not establish tutor accuracy or improvement. WER is recognition error, not pronunciation error. Greek accents are preserved. No model adaptation or selection was performed using these results.'}
    report.update({'partition': args.partition, 'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(), 'pipeline': 'original-v1' if args.baseline else speech.PIPELINE_VERSION, 'repetitions': args.repetitions, 'selection_rule': manifest.get('selection_rule'), 'protocol': f'One model-cold run per language, then {args.repetitions} warm run(s) per clip. Accuracy uses the first warm run; failures count as all reference words deleted. Successful-run latency includes decoding and inference, excludes HTTP and browser. Greek accents and English contractions remain significant. No reference prompting. Process RSS sampled every 20 ms.', 'limitations': 'Small public read-speech sample, not adult learner speech. Local development and holdout partitions of the official FLEURS test split are disjoint by sentence ID across both languages, excluding all previously inspected samples. Holdout is used only after model selection; no learner-error detection accuracy or learning benefit is established.'})
    for language in ('en', 'el'):
        samples = [row for row in manifest['samples'] if row['language'] == language and (args.partition == 'legacy' or row['partition'] == args.partition)]
        if not samples:
            raise RuntimeError(f'No {language} samples')
        speech._model = None
        gc.collect()
        data = (FOLDER / samples[0]['file']).read_bytes()
        _, cold_error, cold_latency, cold_memory = measure(data, language)
        rows, latencies, rtfs, memories = [], [], [], [cold_memory]
        for sample in samples:
            data = (FOLDER / sample['file']).read_bytes()
            if hashlib.sha256(data).hexdigest() != sample['sha256']:
                raise RuntimeError('Benchmark audio checksum mismatch')
            # Measure the source duration even if the app rejects quiet audio.
            # Rejected samples remain in the report and count as failed recognition.
            with av.open(BytesIO(data)) as container:
                duration = sum(frame.samples / frame.sample_rate for frame in container.decode(audio=0))
            outputs = []
            for repetition in range(args.repetitions):
                output, failure, elapsed, memory = measure(data, language)
                memories.append(memory)
                if failure is None:
                    latencies.append(elapsed); rtfs.append(elapsed / duration)
                outputs.append({'text': output['text'], 'failure': failure, 'latency_seconds': round(elapsed, 4)})
            scores = errors(sample['reference'], outputs[0]['text'], language)
            rows.append({'id': sample['id'], 'dataset_id': sample['dataset_id'], 'reference': sample['reference'], 'audio_sha256': sample['sha256'], 'audio_seconds': duration, **scores, 'runs': outputs})
            print(f"{sample['id']}: WER {scores['word_errors'] / scores['reference_words']:.3f}; latency {outputs[0]['latency_seconds']}s", flush=True)
        total_words = sum(row['reference_words'] for row in rows)
        total_characters = sum(row['reference_characters'] for row in rows)
        summary = {'language': language, 'samples': len(rows), 'audio_seconds': round(sum(row['audio_seconds'] for row in rows), 2), 'word_error_rate': sum(row['word_errors'] for row in rows)/total_words, 'character_error_rate': sum(row['character_errors'] for row in rows)/total_characters, 'failed_warm_runs': sum(run['failure'] is not None for row in rows for run in row['runs']), 'cold_model_latency_seconds': round(cold_latency, 3), 'cold_error': cold_error, 'warm_latency_p50_seconds': (round(float(np.percentile(latencies, 50)), 3) if latencies else None), 'warm_latency_p95_seconds': (round(float(np.percentile(latencies, 95)), 3) if latencies else None), 'warm_real_time_factor_p50': (round(float(np.percentile(rtfs, 50)), 3) if rtfs else None), 'peak_process_rss_mib': round(max(memories), 1), 'suggestions_on_reference_speech_per_100_words': round(100 * sum(row['word_errors'] for row in rows)/total_words, 2), 'feedback_metric_note': 'Recognition-induced word suggestions on reference speech, not precision/recall for actual reader mistakes; those need consented human annotation.', 'clips': rows}
        report['languages'].append(summary)
        summary['warm_runs'] = len(rows) * args.repetitions
        summary['warm_real_time_factor_p95'] = round(float(np.percentile(rtfs, 95)), 3) if rtfs else None
        print(f"{language} SUMMARY: WER {summary['word_error_rate']:.4f}, p95 {summary['warm_latency_p95_seconds']}s, RSS {summary['peak_process_rss_mib']} MiB", flush=True)
    folder = ROOT / 'reports'
    folder.mkdir(exist_ok=True)
    path = folder / args.output
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)
    print(path, flush=True)
