"""Durable SQLite queue with a fenced, single-slot CPU process supervisor.

Inference never holds a database transaction. A lease token prevents a worker
from publishing after cancellation, replacement, restart or lease reassignment.
"""
from datetime import datetime
import hashlib
import json
import multiprocessing
import os
import threading
import time
from uuid import uuid4
from fastapi import APIRouter, HTTPException
from sqlmodel import Session, select
from database import InferenceJob, WorkerLease, ReadingSession, Recording, SpeechObservation, engine, transaction, database_path, now
from routing import configuration

router = APIRouter(prefix='/api')
ACTIVE = ('queued','running')
LEASE_SECONDS, MAX_SECONDS, MAX_ATTEMPTS, MAX_QUEUE = 30, 300, 3, 4


def public(job):
    return {'id':job.id,'session_id':job.session_id,'state':job.state,'attempts':job.attempts,
            'created_at':job.created_at,'started_at':job.started_at,'finished_at':job.finished_at,
            'error':job.error,'result':json.loads(job.result) if job.result else None,
            'retryable':job.state in ('failed','cancelled') and job.attempts<MAX_ATTEMPTS}


def invalidate(db, session_id, delete=False, active_only=False):
    for job in db.exec(select(InferenceJob).where(InferenceJob.session_id==session_id)).all():
        if active_only and job.state not in ACTIVE:
            continue
        if delete:
            db.delete(job)
        else:
            job.state,job.result,job.token,job.finished_at = 'cancelled',None,'',now()
            job.error = 'The recording or session changed.'
            db.add(job)
    db.flush()


@router.post('/sessions/{identifier}/jobs',status_code=202)
def enqueue(identifier:str):
    from pilot_runtime import participant
    config = configuration(participant() is not None)
    with transaction() as db:
        row,audio = db.get(ReadingSession,identifier),db.get(Recording,identifier)
        if row is None:
            raise HTTPException(404,'Session not found.')
        if row.status!='active' or row.decision:
            raise HTTPException(409,'Transcribe before selecting the exercise.')
        if audio is None:
            raise HTTPException(422,'Save a recording first.')
        digest = hashlib.sha256(audio.data).hexdigest()
        fingerprint = hashlib.sha256((identifier+digest+json.dumps(config,sort_keys=True)).encode()).hexdigest()
        existing = db.exec(select(InferenceJob).where(InferenceJob.fingerprint==fingerprint)).first()
        if existing:
            return public(existing)
        if len(db.exec(select(InferenceJob).where(InferenceJob.state.in_(ACTIVE))).all())>=MAX_QUEUE:
            raise HTTPException(429,'The local queue is full. Wait for a recording to finish.')
        job = InferenceJob(id=str(uuid4()),session_id=identifier,fingerprint=fingerprint,audio_sha256=digest,config=json.dumps(config,sort_keys=True))
        db.add(job)
        return public(job)


@router.get('/sessions/{identifier}/jobs')
def session_jobs(identifier:str):
    with Session(engine()) as db:
        return [public(j) for j in db.exec(select(InferenceJob).where(InferenceJob.session_id==identifier).order_by(InferenceJob.created_at.desc())).all()]


@router.get('/jobs/{identifier}')
def get_job(identifier:str):
    with Session(engine()) as db:
        job = db.get(InferenceJob,identifier)
        if not job:
            raise HTTPException(404,'Transcription job not found.')
        return public(job)


@router.post('/jobs/{identifier}/cancel')
def cancel(identifier:str):
    with transaction() as db:
        job = db.get(InferenceJob,identifier)
        if not job:
            raise HTTPException(404,'Job not found.')
        if job.state in ACTIVE:
            job.state,job.token,job.finished_at = 'cancelled','',now()
            job.error = 'Transcription cancelled. Your saved recording is available.'
            db.add(job)
        return public(job)


@router.post('/jobs/{identifier}/retry',status_code=202)
def retry(identifier:str):
    with transaction() as db:
        job = db.get(InferenceJob,identifier)
        if not job:
            raise HTTPException(404,'Job not found.')
        if job.state in ACTIVE or job.state=='completed':
            return public(job)
        row,audio = db.get(ReadingSession,job.session_id),db.get(Recording,job.session_id)
        if job.attempts>=MAX_ATTEMPTS or not row or row.status!='active' or row.decision or not audio or hashlib.sha256(audio.data).hexdigest()!=job.audio_sha256:
            raise HTTPException(409,'Retry unavailable. Reopen the session or use a new recording.')
        if json.loads(job.config)!=configuration(json.loads(job.config)['pilot']):
            raise HTTPException(409,'Configuration changed. Start a new job.')
        if len(db.exec(select(InferenceJob).where(InferenceJob.state.in_(ACTIVE))).all())>=MAX_QUEUE:
            raise HTTPException(429,'The local queue is full.')
        job.state,job.error,job.result,job.started_at,job.finished_at = 'queued',None,None,None,None
        db.add(job)
        return public(job)


def claim(owner):
    """One global CPU slot, even if several API processes are accidentally started."""
    stamp = time.time()
    with transaction() as db:
        slot = db.get(WorkerLease,'cpu')
        if slot and slot.owner!=owner and slot.lease_until>stamp:
            return None
        slot = slot or WorkerLease()
        slot.owner,slot.lease_until = owner,stamp+LEASE_SECONDS
        db.add(slot)
        for job in db.exec(select(InferenceJob).where(InferenceJob.state=='running')).all():
            if job.lease_until<=stamp:
                job.state = 'queued' if job.attempts<MAX_ATTEMPTS else 'failed'
                job.token,job.error = '','Worker stopped; recovered from its expired lease.'
                db.add(job)
            else:
                return None
        job = db.exec(select(InferenceJob).where(InferenceJob.state=='queued').order_by(InferenceJob.created_at)).first()
        if job is None:
            return None
        job.state,job.token,job.lease_until = 'running',str(uuid4()),stamp+LEASE_SECONDS
        job.attempts += 1
        job.started_at,job.error = now(),None
        db.add(job)
        return job.id,job.token


def heartbeat(owner, identifier, token):
    with transaction() as db:
        slot,job = db.get(WorkerLease,'cpu'),db.get(InferenceJob,identifier)
        if not slot or slot.owner!=owner or not job or job.token!=token or job.state!='running':
            return False
        slot.lease_until = job.lease_until = time.time()+LEASE_SECONDS
        db.add(slot); db.add(job)
        return True


def failure(identifier,token,message,recover=False):
    with transaction() as db:
        job = db.get(InferenceJob,identifier)
        if job and job.state=='running' and job.token==token:
            job.state = 'queued' if recover and job.attempts<MAX_ATTEMPTS else 'failed'
            job.token,job.error,job.finished_at = '',message,now()
            db.add(job)


def publish(identifier,token,result):
    """CAS result and original ASR observation in the same transaction."""
    from pilot_runtime import participant
    participant()  # Fail closed if consent expired or was withdrawn during inference.
    with transaction() as db:
        job = db.get(InferenceJob,identifier)
        if not job or job.state!='running' or job.token!=token or job.lease_until<time.time():
            return False
        expected=json.loads(job.config)
        if expected!=configuration(expected['pilot']):
            job.state,job.error,job.token='failed','Inference configuration changed. Start a new job.',''
            db.add(job)
            return False
        row,audio = db.get(ReadingSession,job.session_id),db.get(Recording,job.session_id)
        if not row or row.status!='active' or row.decision or not audio or hashlib.sha256(audio.data).hexdigest()!=job.audio_sha256:
            job.state,job.error,job.token = 'cancelled','Session changed during inference.',''
            db.add(job)
            return False
        result['queue_seconds'] = max(0.,(datetime.fromisoformat(job.started_at)-datetime.fromisoformat(job.created_at)).total_seconds())
        result['end_to_end_seconds'] = max(0.,(datetime.fromisoformat(now())-datetime.fromisoformat(job.created_at)).total_seconds())
        job.result,job.state,job.finished_at,job.token = json.dumps(result,ensure_ascii=False),'completed',now(),''
        if db.get(SpeechObservation,row.id) is None:
            db.add(SpeechObservation(session_id=row.id,audio_sha256=job.audio_sha256,payload=job.result))
        db.add(job)
        return True


def child(identifier,token,path):
    os.environ['READLOOPS_DB'] = path
    stopped = threading.Event()
    def watch_lease():
        while not stopped.wait(5):
            try:
                with Session(engine()) as db:
                    job = db.get(InferenceJob,identifier)
                    alive = job and job.state=='running' and job.token==token and job.lease_until>time.time()
                if not alive:
                    os._exit(2)
            except Exception:
                os._exit(3)
    threading.Thread(target=watch_lease,daemon=True).start()
    try:
        from routing import transcribe,suggestions
        from content import BY_ID
        with Session(engine()) as db:
            job = db.get(InferenceJob,identifier)
            row = db.get(ReadingSession,job.session_id)
            audio = db.get(Recording,row.id)
            data,language,reference,config = audio.data,row.language,BY_ID[row.passage_id]['text'],json.loads(job.config)
        result = transcribe(data,language,config)
        result['selective_feedback'] = suggestions(result,reference,language)
        publish(identifier,token,result)
    except Exception as exc:
        from speech import SpeechError
        failure(identifier,token,str(exc) if isinstance(exc,(SpeechError,HTTPException)) else 'Local inference failed. Retry or type your transcript.')
    finally:
        stopped.set()


class Supervisor:
    def __init__(self):
        self.stop_event = threading.Event()
        self.owner = str(uuid4())
        self.thread = None
        self.process = None

    def start(self):
        self.thread = threading.Thread(target=self.run,daemon=True,name='readloops-inference-supervisor')
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=10)

    def run(self):
        import logging
        while not self.stop_event.is_set():
            try:
                claimed = claim(self.owner)
                if claimed:
                    identifier,token = claimed
                    process = multiprocessing.get_context('spawn').Process(target=child,args=(identifier,token,str(database_path())),daemon=True)
                    self.process = process
                    started = time.monotonic()
                    process.start()
                    try:
                        while process.is_alive() and not self.stop_event.wait(1):
                            if not heartbeat(self.owner,identifier,token):
                                break
                            if time.monotonic()-started>MAX_SECONDS:
                                failure(identifier,token,'Transcription exceeded five minutes. Retry or use a shorter recording.')
                                break
                    finally:
                        if process.is_alive():
                            process.terminate()
                        process.join(timeout=5)
                        failure(identifier,token,'Worker stopped before publishing a result.',recover=True)
            except Exception:
                logging.getLogger(__name__).exception('Inference supervisor recovered from an error')
            self.stop_event.wait(1)
        with transaction() as db:
            slot = db.get(WorkerLease,'cpu')
            if slot and slot.owner==self.owner:
                slot.lease_until = 0
                db.add(slot)


def status():
    with Session(engine()) as db:
        slot = db.get(WorkerLease,'cpu')
        jobs = db.exec(select(InferenceJob)).all()
        return {'worker_alive':bool(slot and slot.lease_until>time.time()),'capacity':MAX_QUEUE,
                'states':{s:sum(j.state==s for j in jobs) for s in ('queued','running','completed','failed','cancelled')}}
