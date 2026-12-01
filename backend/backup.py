"""Create a consistent SQLite backup while the application is running."""
from pathlib import Path
from datetime import datetime, timezone
import sqlite3
from contextlib import closing
from database import database_path

if __name__ == '__main__':
    source = database_path()
    if not source.exists():
        raise SystemExit('No database exists yet. Start a reading session first.')
    folder = source.parent / 'backups'
    folder.mkdir(exist_ok=True)
    destination = folder / f"readloops-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sqlite3"
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(destination)) as backup:
        original.backup(backup)
        if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise SystemExit('Backup integrity check failed. Keep the original database.')
    print(destination)
