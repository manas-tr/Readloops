"""Enforce a single enrolled participant per local backend process."""
import json
import os
from fastapi import HTTPException
from sqlmodel import Session
from database import ReadingSession, Recording, engine
from pilot_store import get_participant, participant_path, plan_for, runtime_config


def participant():
    code = os.environ.get('READLOOPS_PILOT_ID')
    if not code:
        return None
    try:
        row = get_participant(code)
        if json.loads(row['config']) != runtime_config():
            raise ValueError('The pilot configuration changed. Restore the enrolled model, content, and policy version before continuing.')
        if os.environ.get('READLOOPS_DB') != str(participant_path(code)):
            raise ValueError('The pilot database does not match the participant. Start it with pilot.py serve.')
        return row
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def status():
    row = participant()
    if row is None:
        return None
    plan = plan_for(row)
    with Session(engine()) as db:
        completed = [step for step in plan if (saved := db.get(ReadingSession, step['session_id'])) and saved.status == 'completed']
    following = next((step for step in plan if step not in completed), None)
    return {'code': row['id'], 'language': row['language'], 'arm': row['arm'], 'completed': len(completed), 'total': len(plan), 'next': following, 'delete_by': row['delete_by'], 'contact': row['contact'], 'notice': 'Voluntary adult pilot. You can stop at any time. Audio stays on this computer. The same practice passages repeat; these checks do not establish long-term learning.'}


def guard_create(identifier, passage_id, mode):
    info = status()
    if info is None:
        return
    next_step = info['next']
    if not next_step or str(identifier) != next_step['session_id'] or passage_id != next_step['passage_id'] or mode != info['arm']:
        raise HTTPException(409, 'Use the next assigned pilot reading. Passage order and exercise policy are fixed for this participant.')


def guard_passage(passage_id):
    row = participant()
    if row is None:
        return
    info = status()
    if info['next'] and passage_id == info['next']['passage_id']:
        return
    with Session(engine()) as db:
        seen = any(step['passage_id'] == passage_id and db.get(ReadingSession, step['session_id']) is not None for step in plan_for(row))
    if not seen:
        raise HTTPException(409, 'This pilot passage has not been opened yet.')


def guard_review(db, row):
    if participant() is None:
        return
    draft = json.loads(row.draft)
    if db.get(Recording, row.id) is None or not draft.get('transcript_reviewed') or not draft.get('transcript', '').strip():
        raise HTTPException(422, 'For the pilot, save a recording and check a transcript against it before continuing. If transcription fails, type the words you heard and confirm the review.')
