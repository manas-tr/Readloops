"""Local experiment observability. No uploads and no automatic winner selection."""
import json
from fastapi import APIRouter,HTTPException
from typing import Literal
from sqlmodel import Session,select
from database import engine,InferenceJob
from learning import export_records,ACTIONS,VERSION,REWARD
from ope import evaluate
from calibration import load_artifact
from jobs import status
from pilot_runtime import participant

router = APIRouter(prefix='/api/lab')


def personal_only():
    if participant() is not None:
        raise HTTPException(409,'The original pilot uses its frozen protocol. Experimental policies require a separate study and consent.')


@router.get('/records')
def records(language:Literal['en','el']):
    personal_only()
    with Session(engine()) as db:
        return export_records(db,language)


@router.get('/report')
def report(language:Literal['en','el']):
    personal_only()
    rows = records(language)
    with Session(engine()) as db:
        results = [json.loads(j.result) for j in db.exec(select(InferenceJob).where(InferenceJob.state=='completed')).all() if j.result]
    selected = [r for r in results if r.get('language')==language]
    import numpy as np
    latency = [r['end_to_end_seconds'] for r in selected if 'end_to_end_seconds' in r]
    artifact = load_artifact()
    return {'version':VERSION,'reward':REWARD,'language':language,'jobs':status(),
            'ope':evaluate(rows,{a:1/len(ACTIONS) for a in ACTIONS}),
            'calibration':{k:{'enabled':v.get('enabled',False),'reason':v.get('reason'),'test':v.get('test')} for k,v in (artifact or {}).get('models',{}).items() if k.startswith(language+':')},
            'inference':{'completed':len(selected),'cascade_runs':sum(bool(r.get('routing',{}).get('used_cascade')) for r in selected),
                         'p50_end_to_end_seconds':float(np.median(latency)) if latency else None,
                         'p95_end_to_end_seconds':float(np.quantile(latency,.95)) if latency else None},
            'notice':'Experiments are separate from the frozen pilot. Inference times include queueing and cold startup. No reviewed calibration means direct medium inference and no automatic trusted suggestions.'}
