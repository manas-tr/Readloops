"""Freeze disjoint development and final checks from already downloaded FLEURS.

No model inference here. Sentence IDs are excluded across both languages, so a
sentence recorded by another speaker cannot leak from development into holdout.
These are local partitions of the official test split, not the official dev set.
"""
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'data' / 'benchmarks' / 'fleurs'


def prepare():
    output = FOLDER / 'reliability-manifest.json'
    if output.exists():
        print(f'Using frozen manifest: {output}')
        return
    original = json.loads((FOLDER / 'manifest.json').read_text(encoding='utf-8'))
    used = {row['dataset_id'] for row in original['samples']}
    all_rows = {}
    for language, config in [('en', 'en_us'), ('el', 'el_gr')]:
        all_rows[language] = pq.read_table(FOLDER / f'{config}-test.parquet', columns=['id', 'audio', 'raw_transcription', 'transcription']).to_pylist()
    manifest = {key: value for key, value in original.items() if key not in {'samples', 'sampling'}}
    manifest.update({'sampling': 'First eligible unique sentence IDs in parquet row order. Exclude all previously inspected sentence IDs across both languages; take 10 development clips per language, then 25 final holdout clips per language. No outcome-based filtering.', 'selection_rule': 'Choose lowest pooled development WER among base, small, medium CPU INT8 with corrected audio processing. Require successful p95 real-time factor <= 2 and process RSS < 4096 MiB in each language. Tie goes to smaller model. Evaluate the selected model and original base pipeline once on the frozen holdout. Do not retune using holdout results.', 'excluded_prior_sentence_ids': sorted(used), 'samples': []})
    for partition, count in [('development', 10), ('holdout', 25)]:
        for language in ('en', 'el'):
            selected = 0
            for index, row in enumerate(all_rows[language]):
                if row['id'] in used:
                    continue
                audio = row['audio']['bytes']
                if not audio:
                    raise RuntimeError('Missing audio; do not silently filter samples.')
                used.add(row['id'])
                filename = f'{partition}-{language}-{selected:02d}.wav'
                (FOLDER / filename).write_bytes(audio)
                manifest['samples'].append({'id': f'{partition}-{language}-{index}', 'dataset_id': row['id'], 'language': language, 'partition': partition, 'original_split': 'test', 'row_index': index, 'file': filename, 'sha256': hashlib.sha256(audio).hexdigest(), 'reference': row['raw_transcription'] or row['transcription']})
                selected += 1
                if selected == count:
                    break
            if selected != count:
                raise RuntimeError('Not enough distinct sentences for the frozen protocol.')
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Frozen {len(manifest["samples"])} samples: {output}')


if __name__ == '__main__':
    prepare()
