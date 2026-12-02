"""Versioned local SQLite storage. No learner data leaves this computer."""
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import os
from sqlalchemy import Column, LargeBinary, event, text
from sqlmodel import SQLModel, Field, Session, create_engine


def now():
    return datetime.now(timezone.utc).isoformat()


class ReadingSession(SQLModel, table=True):
    id: str = Field(primary_key=True)
    passage_id: str
    language: str = Field(index=True)
    split: str
    status: str = Field(default="active", index=True)
    selection_mode: str = "fixed"
    revision: int = 0
    last_write_id: str = ""
    draft: str = '{}'
    decision: str | None = None
    answer: str | None = None
    result: str | None = None
    created_at: str = Field(default_factory=now)
    updated_at: str = Field(default_factory=now)


class Recording(SQLModel, table=True):
    session_id: str = Field(primary_key=True, foreign_key="readingsession.id")
    content_type: str
    data: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class SpeechObservation(SQLModel, table=True):
    """Original pilot ASR output, before learner edits; never a human reference."""
    session_id: str = Field(primary_key=True, foreign_key='readingsession.id')
    audio_sha256: str
    payload: str
    created_at: str = Field(default_factory=now)


class LearningReward(SQLModel, table=True):
    decision_id: str = Field(primary_key=True, foreign_key='readingsession.id')
    outcome_id: str = Field(unique=True, foreign_key='readingsession.id')
    language: str = Field(index=True)
    reward: float
    before_rate: float
    after_rate: float
    created_at: str = Field(default_factory=now)


class InferenceJob(SQLModel, table=True):
    id: str = Field(primary_key=True)
    session_id: str = Field(index=True, foreign_key='readingsession.id')
    fingerprint: str = Field(unique=True)
    audio_sha256: str
    config: str
    state: str = Field(default='queued', index=True)
    attempts: int = 0
    token: str = ''
    lease_until: float = 0
    result: str | None = None
    error: str | None = None
    created_at: str = Field(default_factory=now)
    started_at: str | None = None
    finished_at: str | None = None


class WorkerLease(SQLModel, table=True):
    id: str = Field(default='cpu', primary_key=True)
    owner: str = ''
    lease_until: float = 0


def database_path():
    return Path(os.environ.get('READLOOPS_DB', str(Path(__file__).resolve().parents[1] / 'data' / 'readloops.sqlite3'))).resolve()


@lru_cache(maxsize=8)
def _engine(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f'sqlite:///{Path(path).as_posix()}', connect_args={"check_same_thread": False, "timeout": 10})

    @event.listens_for(engine, 'connect')
    def configure(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=10000')

    with engine.connect() as connection:
        version = connection.exec_driver_sql('PRAGMA user_version').scalar()
        if version not in (0, 1, 2):
            raise RuntimeError('Unsupported database version. Keep the database and restore a compatible app or backup.')
        connection.exec_driver_sql('PRAGMA journal_mode=WAL')
        connection.commit()
    SQLModel.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql('PRAGMA user_version=2')
    return engine


def engine():
    return _engine(str(database_path()))


@contextmanager
def transaction():
    """Serialize write decisions so retries cannot double-count or choose twice."""
    with Session(engine()) as session:
        try:
            session.exec(text('BEGIN IMMEDIATE'))
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
