"""Human-reviewed, language-separated pilot summaries. No invented outcomes."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from text_metrics import errors
from content import BY_ID
from pilot_store import folder, get_participant, participant_path, plan_for, registry, runtime_config, PROTOCOL, TARGET_PER_LANGUAGE
from scoring import align, tokenize


def read_database(participant):
    path = participant_path(participant['id'])
    if not path.exists():
        return [], {}, {}
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        sessions = [dict(row) for row in connection.execute('SELECT * FROM readingsession')]
        audio = {row['session_id']: dict(row) for row in connection.execute('SELECT * FROM recording')}
        observations = {row['session_id']: dict(row) for row in connection.execute('SELECT * FROM speechobservation')}
        return sessions, audio, observations
    finally:
        connection.close()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def export_review(code):
    participant = get_participant(code)
    if json.loads(participant['config']) != runtime_config():
        raise ValueError('Restore this cohort configuration before exporting its review.')
    sessions, audio, _ = read_database(participant)
    root = folder() / 'reviews' / participant['id']
    path = root / 'human-review.json'
    if path.exists():
        raise ValueError('A review already exists. Keep it; do not overwrite human annotations. Finish collection before exporting.')
    rows = []
    for step in plan_for(participant):
        recording = audio.get(step['session_id'])
        if recording is None:
            continue
        suffix = {'audio/wav': '.wav', 'audio/x-wav': '.wav', 'audio/webm': '.webm', 'video/webm': '.webm', 'audio/ogg': '.ogg', 'audio/mpeg': '.mp3', 'audio/mp4': '.m4a'}.get(recording['content_type'], '.audio')
        filename = step['session_id'] + suffix
        root.mkdir(parents=True, exist_ok=True)
        (root / filename).write_bytes(recording['data'])
        # Intentionally omit arm, stage, ASR text, and learner-corrected transcript.
        rows.append({'session_id': step['session_id'], 'audio_file': filename, 'audio_sha256': hashlib.sha256(recording['data']).hexdigest(), 'reference': BY_ID[step['passage_id']]['text'], 'human_transcript': None, 'reviewer_code': '', 'checked_again': False, 'audibility': None})
    if not rows:
        raise ValueError('No pilot recordings are saved yet.')
    rows.sort(key=lambda row: row['session_id'])
    template = {'protocol': PROTOCOL, 'participant_code': participant['id'], 'language': participant['language'], 'instructions': 'A fluent reviewer must listen and type exactly what was said, including changed or omitted words. Do not copy the passage or inspect ASR/learner transcripts first. Use clear, partly_unintelligible, no_speech, or unusable for audibility. Replay once more before setting checked_again=true. A reviewer code is a pseudonym, not a name. This supports text comparison only, not pronunciation scoring.', 'records': rows}
    write_json(path, template)
    return path


def event_counts(reference, transcript, language):
    """Exact text events anchored to reference positions; repeated events count."""
    if not tokenize(transcript, language):
        return Counter(('skipped', i, word[1], '') for i, word in enumerate(tokenize(reference, language)))
    events, additions = Counter(), 0
    for item in align(reference, transcript, language)['differences']:
        boundary = int(item['id']) - additions if item['kind'] == 'added' else item['reference_index']
        expected = ' '.join(word[1] for word in tokenize(item['expected'], language))
        heard = ' '.join(word[1] for word in tokenize(item['heard'], language))
        events[(item['kind'], boundary, expected, heard)] += 1
        additions += item['kind'] == 'added'
    return events


def feedback_counts(reference, machine, human, language):
    proposed = event_counts(reference, machine, language)
    actual = event_counts(reference, human, language)
    matched = sum((proposed & actual).values())
    return {'true_positive': matched, 'false_positive': sum(proposed.values()) - matched, 'false_negative': sum(actual.values()) - matched}


def reviewed_records(participant, audio):
    path = folder() / 'reviews' / participant['id'] / 'human-review.json'
    if not path.exists():
        return {}, []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['protocol'] != PROTOCOL or data['participant_code'] != participant['id'] or data['language'] != participant['language']:
            raise ValueError('Review metadata does not match the participant.')
        if not isinstance(data['records'], list):
            raise ValueError('Review records must be a list.')
        records = {}
        issues = []
        for row in data['records']:
            identifier = row.get('session_id')
            if identifier in records:
                raise ValueError('Duplicate review session ID.')
            recording = audio.get(identifier)
            if recording is None or row.get('audio_sha256') != hashlib.sha256(recording['data']).hexdigest():
                issues.append('A review has missing or changed source audio and was excluded.')
                continue
            text = row.get('human_transcript')
            if row.get('audibility') != 'clear' or row.get('checked_again') is not True or not str(row.get('reviewer_code', '')).strip() or not isinstance(text, str) or not tokenize(text, participant['language']) or len(text) > 6000 or len(tokenize(text, participant['language'])) > 500:
                issues.append('A review is incomplete, unintelligible, or invalid and has no score.')
                continue
            records[identifier] = row
        return records, issues
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f'Invalid human-review file for participant {participant["id"]}: {exc}') from exc


def mean(values):
    return sum(values) / len(values) if values else None


def build_report():
    with registry() as db:
        participants = [dict(row) for row in db.execute('SELECT * FROM participants')]
        feedback = {row['participant_id']: json.loads(row['responses']) for row in db.execute('SELECT * FROM feedback')}
    output = {'protocol': PROTOCOL, 'created_at': datetime.now(timezone.utc).isoformat(), 'target_per_language': TARGET_PER_LANGUAGE, 'prior_checks': 'Steps 1-3 were reported complete by the project owner. No numerical human-feedback results were supplied, so none are inferred.', 'languages': [], 'limitations': 'Feasibility pilot, not a powered effectiveness trial. Two uncalibrated assessment forms, counterbalanced order; six practice sessions repeat two passages. Each participant has an independent cold-start bandit. Primary numbers use human-reviewed transcripts, not ASR. Complete-pair results exclude missing outcomes, whose counts are shown. Selection effects, short-term practice, repeated exercises, and reviewer expectations can affect results. Feedback precision/recall uses strict alignment-derived text events and is exploratory; it does not measure pronunciation. No automatic winner is declared.'}
    output['configuration'] = runtime_config()
    for language in ('en', 'el'):
        arms = []
        for arm in ('fixed', 'adaptive'):
            cohort = [row for row in participants if row['language'] == language and row['arm'] == arm]
            before, after, changes = [], [], []
            ease_ratings, reuse_answers = [], []
            problem_counts = Counter()
            feedback_responses = 0
            totals = Counter()
            issues = []
            for person in cohort:
                if person['status'] != 'active':
                    totals['withdrawn'] += 1
                    continue
                if datetime.now(timezone.utc) >= datetime.fromisoformat(person['delete_by']):
                    totals['expired'] += 1
                    continue
                if json.loads(person['config']) != output['configuration']:
                    raise ValueError('This participant was collected with a different configuration. Restore the cohort configuration before reporting.')
                sessions, recordings, observations = read_database(person)
                totals['asr_saved_recordings'] += len(observations)
                user_feedback = feedback.get(person['id'])
                if user_feedback and any(value is not None for value in user_feedback.values()):
                    feedback_responses += 1
                    if user_feedback['ease'] is not None:
                        ease_ratings.append(user_feedback['ease'])
                    if user_feedback['would_use_again'] is not None:
                        reuse_answers.append(user_feedback['would_use_again'])
                    if user_feedback['problems'] is not None:
                        problem_counts.update(user_feedback['problems'])
                reviews, problems = reviewed_records(person, recordings)
                issues.extend(problems)
                saved = {row['id']: row for row in sessions}
                plan = plan_for(person)
                totals['completed_participants'] += all(step['session_id'] in saved and saved[step['session_id']]['status'] == 'completed' for step in plan)
                rates = {}
                for step in plan:
                    row = saved.get(step['session_id'])
                    if not row:
                        continue
                    totals['opened_sessions'] += 1
                    totals['recorded_sessions'] += step['session_id'] in recordings
                    if step['stage'] == 'practice' and row['answer']:
                        totals['practice_answers'] += 1
                        totals['practice_correct'] += bool(json.loads(row['answer'])['correct'])
                    review = reviews.get(step['session_id'])
                    if not review:
                        continue
                    text = review['human_transcript']
                    reference = BY_ID[step['passage_id']]['text']
                    totals['human_reviewed_recordings'] += 1
                    if row['status'] == 'completed' and step['stage'] in ('before', 'after'):
                        score = errors(reference, text, language)
                        rates[step['stage']] = score['word_errors'] / score['reference_words']
                    observation = observations.get(step['session_id'])
                    if observation and observation['audio_sha256'] == review['audio_sha256']:
                        machine = json.loads(observation['payload'])['text']
                        totals.update(feedback_counts(reference, machine, text, language))
                        score = errors(text, machine, language)
                        totals['asr_word_errors'] += score['word_errors']
                        totals['human_spoken_words'] += score['reference_words']
                        totals['asr_reviewed_recordings'] += 1
                if 'before' in rates and 'after' in rates:
                    before.append(rates['before']); after.append(rates['after'])
                    changes.append(rates['before'] - rates['after'])
            tp, fp, fn = (totals[key] for key in ('true_positive', 'false_positive', 'false_negative'))
            arms.append({'arm': arm, 'enrolled': len(cohort), 'form_a_first': sum(row['form_order'] == 0 for row in cohort), 'withdrawn': totals['withdrawn'], 'expired': totals['expired'], 'completed_participants': totals['completed_participants'], 'paired_human_reviews': len(changes), 'missing_review_pairs': len(cohort) - len(changes) - totals['withdrawn'] - totals['expired'], 'mean_before_word_difference_rate': mean(before), 'mean_after_word_difference_rate': mean(after), 'mean_reduction': mean(changes), 'practice_answers': totals['practice_answers'], 'practice_correct': totals['practice_correct'], 'recorded_sessions': totals['recorded_sessions'], 'human_reviewed_recordings': totals['human_reviewed_recordings'], 'asr_reviewed_recordings': totals['asr_reviewed_recordings'], 'asr_word_error_rate': totals['asr_word_errors'] / totals['human_spoken_words'] if totals['human_spoken_words'] else None, 'raw_asr_suggestion_precision': tp / (tp + fp) if tp + fp else None, 'raw_asr_suggestion_recall': tp / (tp + fn) if tp + fn else None, 'suggestion_true_positive': tp, 'suggestion_false_positive': fp, 'suggestion_false_negative': fn, 'review_issues': dict(Counter(issues))})
            arms[-1].update({'recordings_without_asr_output': totals['recorded_sessions'] - totals['asr_saved_recordings'], 'usability_respondents': feedback_responses, 'ease_rating_count': len(ease_ratings), 'mean_ease_1_to_5': mean(ease_ratings), 'would_use_again_answered': len(reuse_answers), 'would_use_again_yes': sum(reuse_answers), 'problem_categories': dict(problem_counts)})
        difference = arms[1]['mean_reduction'] - arms[0]['mean_reduction'] if all(row['paired_human_reviews'] for row in arms) else None
        output['languages'].append({'language': language, 'arms': arms, 'adaptive_minus_fixed_mean_reduction': difference, 'interpretation': 'No comparison data yet.' if difference is None else 'Descriptive difference only. This small pilot does not establish a causal learning benefit.'})
    output['status'] = 'No participants enrolled' if not participants else 'Pilot data collected; see missing outcomes and limitations'
    return output
