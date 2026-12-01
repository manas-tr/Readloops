"""Select using development only, then compare paired frozen holdout results."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / 'reports'


def read(name):
    path = REPORTS / name
    return json.loads(path.read_text(encoding='utf-8')), hashlib.sha256(path.read_bytes()).hexdigest()


def write(name, value):
    path = REPORTS / name
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)
    print(json.dumps(value, ensure_ascii=False, indent=2))


def select(prefer_accuracy=False):
    candidates, manifests = [], set()
    for profile in ('base', 'small', 'medium'):
        report, digest = read(f'benchmark-development-{profile}.json')
        if report['partition'] != 'development':
            raise ValueError('Model selection must not consume holdout outcomes.')
        manifests.add(report['manifest_sha256'])
        clips = [clip for language in report['languages'] for clip in language['clips']]
        eligible = all(row['warm_real_time_factor_p95'] is not None and row['warm_real_time_factor_p95'] <= 2 and row['peak_process_rss_mib'] < 4096 for row in report['languages'])
        candidates.append({'profile': profile, 'eligible': eligible, 'pooled_word_error_rate': sum(row['word_errors'] for row in clips) / sum(row['reference_words'] for row in clips), 'languages': [{key: row[key] for key in ('language', 'word_error_rate', 'warm_real_time_factor_p95', 'peak_process_rss_mib')} for row in report['languages']], 'report_sha256': digest})
    if len(manifests) != 1:
        raise ValueError('Development manifests differ.')
    eligible = [row for row in candidates if (all(lang['peak_process_rss_mib'] < 4096 for lang in row['languages']) if prefer_accuracy else row['eligible'])]
    if not eligible:
        raise ValueError('No candidate satisfies the predeclared hardware limits.')
    chosen = min(eligible, key=lambda row: row['pooled_word_error_rate'])
    selection = {'created_at': datetime.now(timezone.utc).isoformat(), 'selected_profile': chosen['profile'], 'manifest_sha256': next(iter(manifests)), 'criterion': 'Lowest pooled development WER, p95 RTF <= 2 and process RSS < 4096 MiB separately in both languages. Ties favour smaller models. No holdout results consumed.', 'candidates': candidates}
    if prefer_accuracy:
        selection['criterion'] = 'Lowest pooled development WER among models below 4096 MiB process RSS in both languages. No holdout outcomes consumed.'
        selection['protocol_deviation'] = 'Documented before holdout inference: the original speed limit selected small. Medium improved Greek development WER from 32.1% to 19.9%, while its Greek p95 RTF was 2.089 versus the original limit of 2. The user requested best results, so accuracy takes priority over that initial speed limit. The frozen original protocol and speed-based selection are retained, not rewritten.'
    write('model-selection.json', selection)


def summarize():
    selection, selection_hash = read('model-selection.json')
    baseline, baseline_hash = read('benchmark-holdout-original.json')
    current, current_hash = read('benchmark-latest.json')
    if baseline['partition'] != 'holdout' or current['partition'] != 'holdout' or baseline['manifest_sha256'] != current['manifest_sha256'] or current['manifest_sha256'] != selection['manifest_sha256']:
        raise ValueError('Holdout protocol mismatch.')
    if not current['model'].endswith('-' + selection['selected_profile']):
        raise ValueError('The tested model differs from the selected model.')
    languages = []
    for old in baseline['languages']:
        new = next(row for row in current['languages'] if row['language'] == old['language'])
        a, b = old['clips'], new['clips']
        if [(r['id'], r['audio_sha256'], r['reference_words']) for r in a] != [(r['id'], r['audio_sha256'], r['reference_words']) for r in b]:
            raise ValueError('Reports do not cover the same paired clips.')
        rng = np.random.default_rng(20261201)
        indices = rng.integers(0, len(a), size=(10000, len(a)))
        errors_a = np.array([r['word_errors'] for r in a])
        errors_b = np.array([r['word_errors'] for r in b])
        words = np.array([r['reference_words'] for r in a])
        delta = ((errors_a[indices] - errors_b[indices]).sum(axis=1) / words[indices].sum(axis=1))
        languages.append({'language': old['language'], 'samples': len(a), 'original_wer': old['word_error_rate'], 'updated_wer': new['word_error_rate'], 'wer_reduction_percentage_points': 100 * (old['word_error_rate'] - new['word_error_rate']), 'paired_bootstrap_95_percentage_points': [round(float(x) * 100, 2) for x in np.percentile(delta, [2.5, 97.5])], 'original_failed_runs': old['failed_warm_runs'], 'updated_failed_runs': new['failed_warm_runs'], 'updated_latency_p50_seconds': new['warm_latency_p50_seconds'], 'updated_latency_p95_seconds': new['warm_latency_p95_seconds'], 'updated_peak_rss_mib': new['peak_process_rss_mib']})
    write('reliability-comparison.json', {'created_at': datetime.now(timezone.utc).isoformat(), 'selected_profile': selection['selected_profile'], 'selection_sha256': selection_hash, 'original_report_sha256': baseline_hash, 'updated_report_sha256': current_hash, 'languages': languages, 'limitations': '25 public read-speech clips per language. Paired percentile bootstrap resamples clips 10,000 times with seed 20261201; intervals are descriptive and do not account for repeated speakers. Raw orthography remains significant. No claim of learner-mistake detection, pronunciation scoring, learning gain, or universal best model. Models may have encountered public text in pretraining. Holdout is untouched only with respect to this local model-selection process.'})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['select', 'summarize'])
    parser.add_argument('--prefer-accuracy', action='store_true', help='Disclose an accuracy-first deviation from the original speed criterion, before holdout evaluation.')
    args = parser.parse_args()
    select(args.prefer_accuracy) if args.action == 'select' else summarize()
