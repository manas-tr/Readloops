"""Local operational metrics with bounded labels and no learner identifiers.

Job metrics are SQLite snapshot gauges, not misleading counters that decrease
when a learner deletes a session. HTTP counters reset normally with the process.
"""
import json
import math
from time import perf_counter,time
from prometheus_client import CollectorRegistry,Counter,Histogram,generate_latest,CONTENT_TYPE_LATEST,ProcessCollector,GCCollector
from prometheus_client.core import GaugeMetricFamily
from fastapi import Response
from sqlalchemy import text
from database import engine

REGISTRY=CollectorRegistry(auto_describe=False)
ProcessCollector(registry=REGISTRY)
GCCollector(registry=REGISTRY)
REQUESTS=Counter('readloops_http_requests_total','Completed HTTP requests; route templates only.',['method','route','status'],registry=REGISTRY)
LATENCY=Histogram('readloops_http_request_duration_seconds','HTTP response duration, excluding scrapes.',['method','route'],buckets=(.005,.01,.025,.05,.1,.25,.5,1,2,5,15,60),registry=REGISTRY)
STATES=('queued','running','completed','failed','cancelled')
LANGUAGES=('en','el')


def percentile(values,fraction):
    ordered=sorted(values)
    position=(len(ordered)-1)*fraction
    lower=int(position)
    return ordered[lower]+(ordered[min(lower+1,len(ordered)-1)]-ordered[lower])*(position-lower)


class OperationalCollector:
    def collect(self):
        success=GaugeMetricFamily('readloops_metrics_collection_success','Whether the database metrics could be read.')
        try:
            with engine().connect() as db:
                counts=db.execute(text('SELECT s.language,j.state,COUNT(*),SUM(j.attempts),SUM(MAX(j.attempts-1,0)) FROM inferencejob j JOIN readingsession s ON s.id=j.session_id GROUP BY s.language,j.state')).all()
                lease=db.execute(text("SELECT lease_until FROM workerlease WHERE id='cpu'")).scalar()
                # Extract numbers in SQLite. Never fetch transcripts into the exporter.
                samples={language:db.execute(text("SELECT json_extract(j.result,'$.processing_seconds'),json_extract(j.result,'$.queue_seconds'),json_extract(j.result,'$.end_to_end_seconds') FROM inferencejob j JOIN readingsession s ON s.id=j.session_id WHERE s.language=:language AND j.state='completed' AND j.result IS NOT NULL ORDER BY j.finished_at DESC LIMIT 100"),{'language':language}).all() for language in LANGUAGES}
            jobs=GaugeMetricFamily('readloops_jobs','Retained job count; decreases when sessions are deleted.',labels=['language','state'])
            attempts=GaugeMetricFamily('readloops_job_attempts','Attempts across retained jobs; snapshot gauge.',labels=['language'])
            retries=GaugeMetricFamily('readloops_job_retries','Extra attempts across retained jobs; snapshot gauge.',labels=['language'])
            indexed={(row[0],row[1]):row for row in counts}
            for language in LANGUAGES:
                for state in STATES:
                    jobs.add_metric([language,state],indexed.get((language,state),(None,None,0))[2])
                attempts.add_metric([language],sum(row[3] for row in counts if row[0]==language))
                retries.add_metric([language],sum(row[4] for row in counts if row[0]==language))
            yield jobs;yield attempts;yield retries
            worker=GaugeMetricFamily('readloops_worker_up','One when the CPU supervisor lease is current.',value=float(bool(lease and lease>time())))
            yield worker
            latency=GaugeMetricFamily('readloops_inference_latency_seconds','Latency quantiles of the latest 100 retained completed jobs per language.',labels=['language','phase','quantile'])
            size=GaugeMetricFamily('readloops_inference_samples','Valid latency sample count per phase, maximum 100.',labels=['language','phase'])
            for language in LANGUAGES:
                for index,phase in enumerate(('processing','queue','end_to_end')):
                    values=[float(row[index]) for row in samples[language] if isinstance(row[index],(int,float)) and math.isfinite(row[index]) and row[index]>=0]
                    size.add_metric([language,phase],len(values))
                    if values:
                        for quantile in (.5,.95):
                            latency.add_metric([language,phase,str(quantile)],percentile(values,quantile))
            yield latency;yield size
            success.add_metric([],1)
        except Exception:
            # Prometheus can distinguish an exporter/database failure from no jobs.
            success.add_metric([],0)
        yield success


REGISTRY.register(OperationalCollector())


class MetricsMiddleware:
    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope.get('path')=='/metrics':
            return await self.app(scope,receive,send)
        started,status=perf_counter(),500
        async def tracked(message):
            nonlocal status
            if message['type']=='http.response.start':
                status=message['status']
            await send(message)
        try:
            await self.app(scope,receive,tracked)
        finally:
            path=getattr(scope.get('route'),'path','unmatched')
            # Static files and unknown URLs never become arbitrary metric labels.
            route=path if path.startswith('/api/') else 'frontend' if path=='/' else 'unmatched'
            method=scope.get('method','OTHER')
            if method not in ('GET','POST','PUT','DELETE','PATCH','HEAD','OPTIONS'):
                method='OTHER'
            REQUESTS.labels(method,route,str(status)).inc()
            LATENCY.labels(method,route).observe(perf_counter()-started)


def metrics():
    return Response(generate_latest(REGISTRY),headers={'Content-Type':CONTENT_TYPE_LATEST,'Cache-Control':'no-store'})
