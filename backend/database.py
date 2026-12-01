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
        if version not in (0, 1):
            raise RuntimeError('Unsupported database version. Keep the database and restore a compatible app or backup.')
        connection.exec_driver_sql('PRAGMA journal_mode=WAL')
        connection.commit()
    SQLModel.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql('PRAGMA user_version=1')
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
