"""Integration check using this run's own demo sessions. No microphone or pilot data."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import urllib.parse
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]


def request(base,path,method='GET',body=None,headers=None):
    if isinstance(body,dict):
        body=json.dumps(body).encode()
        headers={**(headers or {}),'Content-Type':'application/json'}
    req=urllib.request.Request(base+path,data=body,method=method,headers=headers or {})
    with urllib.request.urlopen(req,timeout=20) as response:
        data=response.read()
        return json.loads(data) if 'json' in response.headers.get('Content-Type','') else data.decode()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',default='http://127.0.0.1:8080')
    parser.add_argument('--prometheus',default='http://127.0.0.1:9090')
    parser.add_argument('--with-audio',action='store_true',help='Use previously downloaded public FLEURS clips; never download or record')
    parser.add_argument('--restart',action='store_true',help='Restart only this Compose project app to verify persistence')
    args=parser.parse_args()
    report={'verified_at':datetime.now(timezone.utc).isoformat(),'checks':{},'languages':[],
            'notice':'Local integration check with synthetic typed content or public FLEURS clips. Not learner outcomes or a new accuracy benchmark.'}
    own_sessions=[]
    try:
        health=request(args.app,'/api/health')
        assert health['status']=='ok' and not health['pilot']
        report['checks']['health']=True
        assert '<div id="root">' in request(args.app,'/')
        report['checks']['frontend_served']=True
        for language in ('en','el'):
            identifier=str(uuid4())
            row=request(args.app,'/api/sessions','POST',{'id':identifier,'passage_id':language+'-practice-bookshop','mode':'learning-comparison'})
            own_sessions.append(identifier)
            if args.with_audio:
                path=ROOT/'data/benchmarks/fleurs'/f'{language}-00.wav'
                if not path.exists():
                    raise RuntimeError('Public audio fixture missing. Run without --with-audio, or prepare the documented FLEURS benchmark.')
                row=request(args.app,f'/api/sessions/{identifier}/audio','PUT',path.read_bytes(),{'If-Match':str(row['revision']),'Content-Type':'audio/wav'})
                job=request(args.app,f'/api/sessions/{identifier}/jobs','POST')
                assert request(args.app,f'/api/sessions/{identifier}/jobs','POST')['id']==job['id']
                deadline=time.monotonic()+330
                while time.monotonic()<deadline:
                    job=request(args.app,'/api/jobs/'+job['id'])
                    if job['state'] not in ('queued','running'):break
                    time.sleep(1)
                assert job['state']=='completed',job.get('error')
                assert job['result']['text'].strip() and job['result']['language']==language
                report['languages'].append({'language':language,'actual_inference':True,'model':job['result']['model'],
                    'audio_seconds':job['result']['audio_seconds'],'end_to_end_seconds':job['result']['end_to_end_seconds']})
                print(language.upper()+': real local inference completed',flush=True)
            else:
                draft={**row['draft'],'step':1,'transcript':'Typed demonstration only.' if language=='en' else 'Παράδειγμα κειμένου.'}
                row=request(args.app,f'/api/sessions/{identifier}','PUT',{'revision':row['revision'],'write_id':str(uuid4()),'draft':draft})
                report['languages'].append({'language':language,'actual_inference':False,'draft_saved':True})
        if args.restart:
            subprocess.run(['docker','compose','restart','app'],cwd=ROOT,check=True)
            deadline=time.monotonic()+90
            while time.monotonic()<deadline:
                try:
                    if request(args.app,'/api/health')['status']=='ok':break
                except Exception:pass
                time.sleep(1)
            for identifier in own_sessions:
                assert request(args.app,'/api/sessions/'+identifier)['id']==identifier
                if args.with_audio:
                    assert request(args.app,f'/api/sessions/{identifier}/jobs')[0]['state']=='completed'
            report['checks']['restart_persistence']=True
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            targets=request(args.prometheus,'/api/v1/targets')['data']['activeTargets']
            if any(t['labels'].get('job')=='readloops' and t['health']=='up' for t in targets):break
            time.sleep(1)
        assert any(t['labels'].get('job')=='readloops' and t['health']=='up' for t in targets)
        report['checks']['prometheus_target_up']=True
        query=urllib.parse.quote('readloops_metrics_collection_success')
        series=request(args.prometheus,'/api/v1/query?query='+query)['data']['result']
        assert series and series[0]['value'][1]=='1'
        report['checks']['metrics_ingested']=True
        text=request(args.app,'/metrics')
        assert all(identifier not in text for identifier in own_sessions)
        report['checks']['no_session_ids_in_metrics']=True
    finally:
        # Delete only the exact sessions this process created, never a user's data.
        for identifier in own_sessions:
            request(args.app,'/api/sessions/'+identifier,'DELETE')
    report['checks']['own_demo_sessions_removed']=True
    (ROOT/'reports/docker-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':main()
