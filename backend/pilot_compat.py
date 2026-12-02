"""Route an existing frozen cohort to its byte-for-byte earlier application.

Only public source/static assets are retained, not participant data or models.
The current CLI never rewrites the participant configuration to bypass a guard.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
FROZEN_HASH='56e7c2472c21e69eb62dff221bb88f1b0d49e06af75e40925bf43b8e34fce107'
FROZEN=ROOT/'compat/pilot_v010'


def verify_snapshot():
    manifest=json.loads((FROZEN/'manifest.json').read_text(encoding='utf-8'))
    for relative,digest in manifest['files'].items():
        path=(FROZEN/relative).resolve()
        if not path.is_relative_to(FROZEN.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError('Frozen pilot snapshot changed. Restore it before continuing this cohort.')
    return manifest


def needs_frozen(registry):
    if not registry.exists():
        return False
    with closing(sqlite3.connect(registry.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        configs=[json.loads(row[0]) for row in db.execute('SELECT config FROM participants')]
    return bool(configs) and all(c.get('implementation_sha256')==FROZEN_HASH for c in configs)


def dispatch():
    if os.environ.get('READLOOPS_FROZEN_RUNTIME')=='1':
        return
    root=Path(os.environ.get('READLOOPS_PILOT_ROOT',str(ROOT/'data/pilot'))).resolve()
    if needs_frozen(root/'registry.sqlite3'):
        verify_snapshot()
        env={**os.environ,'READLOOPS_PILOT_ROOT':str(root),'READLOOPS_FROZEN_RUNTIME':'1'}
        print('Using the frozen 0.10 pilot runtime. For pilot readings, open http://127.0.0.1:8000 directly; no Vite terminal is needed.',flush=True)
        raise SystemExit(subprocess.call([sys.executable,str(Path(__file__).with_name('pilot_compat.py')),*sys.argv[1:]],env=env,cwd=ROOT))


def main():
    verify_snapshot()
    sys.path.insert(0,str(FROZEN/'backend'))
    import speech
    # Point immutable old code to the already installed, pinned shared weights.
    speech.MODEL_DIR=ROOT/'models'/('faster-whisper-'+speech.MODEL_ID.rsplit('-',1)[-1])
    import pilot_store
    if pilot_store.runtime_config()['implementation_sha256']!=FROZEN_HASH:
        raise ValueError('Frozen runtime configuration does not match its cohort.')
    import main as legacy_main
    from fastapi.staticfiles import StaticFiles
    legacy_main.app.mount('/',StaticFiles(directory=FROZEN/'frontend/dist',html=True),name='frozen-pilot-ui')
    import pilot
    pilot.main()


if __name__=='__main__':
    main()
