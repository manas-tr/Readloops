"""Local, consented feasibility pilot. No identity, recruitment, or cloud service."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
from uuid import UUID, uuid4, uuid5

PROTOCOL = 'adult-feasibility-v1'
CONSENT_VERSION = 'adult-local-v1'
TARGET_PER_LANGUAGE = 8
RETENTION_DAYS = 90
ROOT = Path(__file__).resolve().parents[1]
CONSENT = {
    'en': '''ReadLoops adult pilot
You must be 18 or older. Taking part is voluntary and unpaid. You can pause or
stop without giving a reason. This is a prototype, not a diagnosis or treatment.
You will read two different assessment passages and six practice readings with repeated passages,
review transcripts, and answer exercises. Allow about 30 minutes, with breaks.
Exercise selection is randomly assigned. Better learning is not established.
Audio, transcripts, answers, consent time, and a random participant code are
stored on this computer. No name or birth date is requested. Your voice may
identify you. The organiser and designated reviewers can access these files.
Unsaved text can remain in the browser tab. Close all participant tabs when
withdrawing or finishing to clear this temporary copy.
Keep your code and contact the organiser to withdraw. Withdrawal removes your
local participant data and review exports; already shared aggregate summaries
cannot always be recalled. The organiser must also remove any backup copies.
A minimal code, assignment, dates and withdrawal record remains to count withdrawals.
The organiser will delete personal pilot data within 90 days. Only aggregate
counts and outcomes may be shared. Recordings and transcripts will not be
published, used for model training, or included in the demo under this consent.
Ask questions before agreeing. An accessible explanation can be read aloud.''',
    'el': '''Πιλοτική δοκιμή του ReadLoops για ενήλικες
Πρέπει να είστε τουλάχιστον 18 ετών. Η συμμετοχή είναι εθελοντική και χωρίς
αμοιβή. Μπορείτε να κάνετε διάλειμμα ή να σταματήσετε χωρίς να δώσετε λόγο.
Το ReadLoops είναι πρωτότυπο και δεν παρέχει διάγνωση ή θεραπεία.
Θα διαβάσετε δύο διαφορετικά κείμενα αξιολόγησης και θα κάνετε έξι αναγνώσεις
εξάσκησης με επαναλαμβανόμενα κείμενα,
θα ελέγξετε τις μεταγραφές και θα απαντήσετε σε ασκήσεις. Υπολογίστε περίπου
30 λεπτά, με διαλείμματα. Η μέθοδος επιλογής ασκήσεων ορίζεται τυχαία.
Δεν έχει αποδειχθεί ότι κάποια μέθοδος βελτιώνει περισσότερο την ανάγνωση.
Οι ηχογραφήσεις, οι μεταγραφές, οι απαντήσεις, η ώρα συγκατάθεσης και ένας
τυχαίος κωδικός αποθηκεύονται σε αυτόν τον υπολογιστή. Δεν ζητείται όνομα ή
ημερομηνία γέννησης. Η φωνή σας μπορεί να σας ταυτοποιήσει. Ο διοργανωτής
και οι ορισμένοι αξιολογητές έχουν πρόσβαση στα αρχεία.
Μη αποθηκευμένο κείμενο μπορεί να παραμένει στην καρτέλα του προγράμματος
περιήγησης. Κλείστε όλες τις καρτέλες σας στο τέλος ή κατά την αποχώρηση.
Κρατήστε τον κωδικό σας. Μπορείτε να ζητήσετε από τον διοργανωτή αποχώρηση
και διαγραφή των τοπικών δεδομένων και των αντιγράφων αξιολόγησης. Συγκεντρωτικά
αποτελέσματα που έχουν ήδη κοινοποιηθεί μπορεί να μην ανακληθούν. Ο διοργανωτής
πρέπει επίσης να διαγράψει τυχόν αντίγραφα ασφαλείας.
Διατηρείται μια ελάχιστη εγγραφή με κωδικό, ομάδα, ημερομηνίες και αποχώρηση,
ώστε να καταμετρώνται οι αποχωρήσεις, χωρίς ηχογραφήσεις ή μεταγραφές.
Τα προσωπικά δεδομένα διαγράφονται εντός 90 ημερών. Κοινοποιούνται μόνο
συγκεντρωτικά αποτελέσματα. Οι ηχογραφήσεις και οι μεταγραφές δεν δημοσιεύονται,
δεν χρησιμοποιούνται για εκπαίδευση μοντέλων και δεν περιλαμβάνονται σε βίντεο
επίδειξης με αυτή τη συγκατάθεση. Ρωτήστε ό,τι χρειάζεστε πριν συμφωνήσετε.''',
}


def folder():
    return Path(os.environ.get('READLOOPS_PILOT_ROOT', ROOT / 'data' / 'pilot')).resolve()


@contextmanager
def registry():
    root = folder()
    root.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(root / 'registry.sqlite3', timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('CREATE TABLE IF NOT EXISTS participants (id TEXT PRIMARY KEY, language TEXT NOT NULL, arm TEXT NOT NULL, form_order INTEGER NOT NULL, consent_version TEXT NOT NULL, consent_text TEXT NOT NULL, consented_at TEXT NOT NULL, delete_by TEXT NOT NULL, contact TEXT NOT NULL, status TEXT NOT NULL, config TEXT NOT NULL)')
        connection.execute('CREATE TABLE IF NOT EXISTS allocation (language TEXT PRIMARY KEY, remaining TEXT NOT NULL)')
        connection.execute('CREATE TABLE IF NOT EXISTS feedback (participant_id TEXT PRIMARY KEY, responses TEXT NOT NULL)')
        connection.commit()
        connection.execute('BEGIN IMMEDIATE')
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def runtime_config():
    from content import PASSAGES
    from policy import POLICY_VERSION
    import speech
    implementation = b'\0'.join((Path(__file__).parent / name).read_bytes() for name in ('policy.py', 'scoring.py', 'exercises.py', 'speech.py', 'sessions.py', 'pilot_runtime.py'))
    return {'protocol': PROTOCOL, 'implementation_sha256': hashlib.sha256(implementation).hexdigest(), 'content_sha256': hashlib.sha256(json.dumps(PASSAGES, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), 'policy': POLICY_VERSION, 'model': speech.MODEL_ID, 'model_revision': speech.MODEL_REVISION, 'speech_pipeline': speech.PIPELINE_VERSION}


def participant_path(code):
    code = str(UUID(code))
    root = folder() / 'participants'
    path = (root / f'{code}.sqlite3').resolve()
    if path.parent != root.resolve():
        raise ValueError('Invalid participant path.')
    return path


def enroll(language, contact, adult, consent):
    """Called only after the participant has actually agreed. Never infer consent."""
    if language not in CONSENT or not contact.strip() or not adult or not consent:
        raise ValueError('Adult confirmation, informed consent, language, and organiser contact are required.')
    with registry() as db:
        configuration = json.dumps(runtime_config(), sort_keys=True)
        existing = db.execute('SELECT config FROM participants LIMIT 1').fetchone()
        if existing and existing[0] != configuration:
            raise ValueError('This cohort was started with another configuration. Restore it, or explicitly define a separate new cohort directory.')
        count = db.execute('SELECT count(*) FROM participants WHERE language=?', (language,)).fetchone()[0]
        if count >= TARGET_PER_LANGUAGE:
            raise ValueError('This feasibility cohort is full. Analyse it before defining another protocol.')
        allocation = db.execute('SELECT remaining FROM allocation WHERE language=?', (language,)).fetchone()
        remaining = json.loads(allocation[0]) if allocation else []
        if not remaining:
            remaining = [[arm, order] for arm in ('fixed', 'adaptive') for order in (0, 1)]
            random.SystemRandom().shuffle(remaining)
        arm, order = remaining.pop()
        db.execute('INSERT OR REPLACE INTO allocation VALUES (?, ?)', (language, json.dumps(remaining)))
        code = str(uuid4())
        now = datetime.now(timezone.utc)
        db.execute('INSERT INTO participants VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (code, language, arm, order, CONSENT_VERSION, CONSENT[language], now.isoformat(), (now + timedelta(days=RETENTION_DAYS)).isoformat(), contact.strip(), 'active', configuration))
    return get_participant(code)


def get_participant(code, require_active=True):
    code = str(UUID(code))
    with registry() as db:
        row = db.execute('SELECT * FROM participants WHERE id=?', (code,)).fetchone()
    if row is None:
        raise ValueError('Unknown participant code.')
    result = dict(row)
    if require_active and (row['status'] != 'active' or datetime.now(timezone.utc) >= datetime.fromisoformat(row['delete_by'])):
        raise ValueError('Consent is withdrawn or its retention period has ended. Do not continue this session.')
    return result


def plan_for(participant):
    from content import PASSAGES
    language = participant['language']
    evaluations = [p['id'] for p in PASSAGES if p['language'] == language and p['split'] == 'evaluation']
    practices = [p['id'] for p in PASSAGES if p['language'] == language and p['split'] == 'practice']
    if len(evaluations) != 2 or len(practices) < 2:
        raise ValueError('This protocol requires exactly two assessment forms and at least two practice passages.')
    if participant['form_order']:
        evaluations.reverse()
    ids = [evaluations[0], *[practices[i % len(practices)] for i in range(6)], evaluations[1]]
    return [{'session_id': str(uuid5(UUID(participant['id']), f'{PROTOCOL}:{i}')), 'passage_id': identifier, 'stage': 'before' if i == 0 else 'after' if i == 7 else 'practice', 'number': i + 1} for i, identifier in enumerate(ids)]


def withdraw(code):
    """Revoke first, then delete only this UUID's verified files. Close its server first."""
    participant = get_participant(code, require_active=False)
    code = participant['id']
    with registry() as db:
        db.execute("UPDATE participants SET status='withdrawn', contact='', consent_text='' WHERE id=?", (code,))
        db.execute('DELETE FROM feedback WHERE participant_id=?', (code,))
    path = participant_path(code)
    # Only exact participant database filenames, never wildcard deletion.
    for candidate in (path, Path(str(path) + '-wal'), Path(str(path) + '-shm')):
        if candidate.resolve().parent != path.parent.resolve():
            raise ValueError('Unsafe deletion path.')
        candidate.unlink(missing_ok=True)
    review_root = (folder() / 'reviews').resolve()
    review = review_root / code
    if review.exists():
        if review.is_symlink() or review.resolve().parent != review_root:
            raise ValueError('Unsafe review folder.')
        shutil.rmtree(review)
    return {'withdrawn': True, 'code': code, 'notice': 'Remove any separately made backups or shared exports too. The registry retains only minimal withdrawal/allocation metadata.'}


def save_feedback(code, ease, would_use_again, problems):
    person = get_participant(code)
    if ease is not None and (type(ease) is not int or not 1 <= ease <= 5):
        raise ValueError('Ease must be 1 to 5, or left unanswered.')
    if would_use_again is not None and type(would_use_again) is not bool:
        raise ValueError('Would-use-again must be yes, no, or unanswered.')
    allowed = {'recording', 'transcription', 'navigation', 'saving', 'exercises'}
    if problems is not None and (not isinstance(problems, list) or not set(problems) <= allowed):
        raise ValueError('Use only the listed usability problem categories.')
    responses = {'ease': ease, 'would_use_again': would_use_again, 'problems': sorted(set(problems)) if problems is not None else None}
    with registry() as db:
        db.execute('INSERT OR REPLACE INTO feedback VALUES (?, ?)', (person['id'], json.dumps(responses)))
    return responses
