"""Download a fixed, attributed FLEURS test sample. No account or paid service.

The upstream parquet row groups require downloading about 840 MB in total.
Only the first five test rows per language are extracted; no cherry-picking.
"""
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen, Request
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'data' / 'benchmarks' / 'fleurs'
DATASET = 'google/fleurs'


def read_json(url):
    with urlopen(url, timeout=90) as response:
        return json.load(response)


def download(url, destination, expected_size):
    if destination.exists() and destination.stat().st_size == expected_size:
        return
    partial = destination.with_suffix('.partial')
    for attempt in range(4):
        offset = partial.stat().st_size if partial.exists() else 0
        try:
            request = Request(url, headers={'Range': f'bytes={offset}-'} if offset else {})
            with urlopen(request, timeout=90) as response:
                mode = 'ab' if offset and response.status == 206 else 'wb'
                with partial.open(mode) as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
            if partial.stat().st_size != expected_size:
                raise RuntimeError('Download size mismatch')
            partial.replace(destination)
            return
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2)


if __name__ == '__main__':
    FOLDER.mkdir(parents=True, exist_ok=True)
    revision = '168de341b3db6859a9bac1c50a2ef5e3b47647e0'  # Frozen test data revision.
    manifest = {'dataset': DATASET, 'dataset_revision': revision, 'license': 'CC-BY-4.0', 'attribution': 'FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech, Google, 2022; https://huggingface.co/datasets/google/fleurs', 'sampling': 'First five rows of the first test shard per language, selected before inference', 'samples': []}
    for language, config, size in [('en', 'en_us', 401722686), ('el', 'el_gr', 438177399)]:
        url = f'https://huggingface.co/datasets/google/fleurs/resolve/{revision}/{config}/test/0000.parquet'
        destination = FOLDER / f'{config}-test.parquet'
        print(f'Downloading {config} test shard ({size / 1e6:.1f} MB)...', flush=True)
        download(url, destination, size)
        batch = next(pq.ParquetFile(destination).iter_batches(batch_size=5, columns=['id', 'audio', 'transcription', 'raw_transcription']))
        for index, row in enumerate(batch.to_pylist()):
            audio = row['audio']['bytes']
            if not audio:
                raise RuntimeError('The parquet sample contains no embedded audio.')
            filename = f'{language}-{index:02d}.wav'
            (FOLDER / filename).write_bytes(audio)
            manifest['samples'].append({'id': f'{config}-test-{index}', 'dataset_id': row['id'], 'language': language, 'split': 'test', 'row_index': index, 'file': filename, 'sha256': hashlib.sha256(audio).hexdigest(), 'reference': row['raw_transcription'] or row['transcription']})
        print(f'Extracted five {language} samples.', flush=True)
    (FOLDER / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Benchmark manifest ready:', FOLDER / 'manifest.json', flush=True)
