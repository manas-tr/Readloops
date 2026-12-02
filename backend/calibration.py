"""Separate human-label calibration for routing and suggestion validity.

No artifact means abstention. Existing pilot consent does not authorize fitting.
Participant/audio-disjoint train, calibration and test partitions are required.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import numpy as np
from model_profiles import PROFILES

ROOT = Path(__file__).resolve().parents[1]
FEATURE_NAMES = ('logprob','no_speech','compression','warnings','gain','duration','changed','skipped','added')
DOMAIN = 'consented-adult-reading'


def signature():
    digest = hashlib.sha256(json.dumps(PROFILES,sort_keys=True).encode())
    for name in ('speech.py','routing.py','calibration.py','scoring.py'):
        digest.update((Path(__file__).parent/name).read_bytes())
    return digest.hexdigest()


def artifact_path():
    return Path(os.environ.get('READLOOPS_CALIBRATION',str(ROOT/'data/calibration/active.json')))


def features(result, difference=None):
    q = result.get('quality',{})
    kind = difference.get('kind') if difference else None
    return [max(-5.,min(0.,q.get('min_avg_logprob',-5)))/5,
            max(0.,min(1.,q.get('max_no_speech',1))),
            max(0.,min(5.,q.get('max_compression',5)))/5,
            min(1.,len(result.get('warnings',[]))/3),min(1.,result.get('input_gain',1)/100),
            min(1.,result.get('audio_seconds',120)/120),
            float(kind=='changed'),float(kind=='skipped'),float(kind=='added')]


def sigmoid(value):
    return 1/(1+np.exp(-np.clip(value,-30,30)))


def fit(x,y):
    x = np.column_stack((np.ones(len(x)),np.asarray(x)))
    weights = np.zeros(x.shape[1])
    for _ in range(800):
        gradient = x.T@(sigmoid(x@weights)-y)/len(y)
        gradient[1:] += .01*weights[1:]
        weights -= .2*gradient
    return weights.tolist()


def probability(weights,x):
    return float(sigmoid(np.dot(weights,[1.,*x])))


def lower_bound(successes,n):
    if not n:
        return 0.
    z,p = 1.96,successes/n
    return (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)


def metrics(rows,weights,threshold):
    probabilities = [probability(weights,r['features']) for r in rows]
    selected = [r for r,p in zip(rows,probabilities) if p>=threshold]
    tp,positives = sum(r['label'] for r in selected),sum(r['label'] for r in rows)
    participants = {r['participant'] for r in selected}
    entirely_correct = sum(all(r['label'] for r in selected if r['participant']==person) for person in participants)
    return {'samples':len(rows),'accepted':len(selected),'true_positives':tp,
            'false_positives':len(selected)-tp,'false_negatives':positives-tp,
            'precision':tp/len(selected) if selected else None,'candidate_recall':tp/positives if positives else None,
            'coverage':len(selected)/len(rows) if rows else 0,'precision_lower_95':lower_bound(tp,len(selected)),
            'accepted_participants':len(participants),'participant_all_correct_lower_95':lower_bound(entirely_correct,len(participants)),
            'brier':float(np.mean([(p-r['label'])**2 for p,r in zip(probabilities,rows)])) if rows else None}


def train(rows):
    people = {p:set() for p in ('train','calibration','test')}
    audio = {p:set() for p in people}
    ids = set()
    for r in rows:
        p = r['partition']
        if p not in people or r['language'] not in ('en','el') or r['kind'] not in ('routing','feedback') or r['profile'] not in ('small','medium'):
            raise ValueError('Invalid partition, language, target or profile.')
        if r['signature']!=signature() or r.get('domain')!=DOMAIN or r.get('reviewed') is not True or r.get('authorized_for_calibration') is not True or not r.get('reviewer'):
            raise ValueError('Current pipeline, human review and calibration permission required. Pilot consent does not authorize model fitting.')
        if r['id'] in ids or r['label'] not in (0,1) or len(r['features'])!=len(FEATURE_NAMES) or not np.isfinite(r['features']).all():
            raise ValueError('Duplicate ID, invalid label or features.')
        ids.add(r['id']); people[p].add(r['participant']); audio[p].add(r['audio_sha256'])
    for a,b in (('train','calibration'),('train','test'),('calibration','test')):
        if people[a]&people[b] or audio[a]&audio[b]:
            raise ValueError('Participant or recording leakage across partitions.')
    models = {}
    for language in ('en','el'):
        for kind in ('routing','feedback'):
            for profile in ('small','medium'):
                group = [r for r in rows if (r['language'],r['kind'],r['profile'])==(language,kind,profile)]
                parts = {p:[r for r in group if r['partition']==p] for p in people}
                key = f'{language}:{kind}:{profile}'
                if any(len(parts[p])<20 or len({r['participant'] for r in parts[p]})<2 for p in parts) or len({r['label'] for r in parts['train']})<2:
                    models[key] = {'enabled':False,'reason':'Need both training classes and 20 labels from two people in each disjoint partition.'}
                    continue
                weights = fit([r['features'] for r in parts['train']],np.array([r['label'] for r in parts['train']]))
                candidates = []
                for t in np.linspace(0,1,101):
                    m = metrics(parts['calibration'],weights,t)
                    if m['participant_all_correct_lower_95']>=.8 and m['accepted_participants']>=20:
                        candidates.append(t)
                threshold = float(min(candidates)) if candidates else 1.1
                heldout = metrics(parts['test'],weights,threshold)
                enabled = heldout['accepted_participants']>=20 and heldout['participant_all_correct_lower_95']>=.8
                models[key] = {'enabled':enabled,'weights':weights,'threshold':threshold,
                    'calibration':metrics(parts['calibration'],weights,threshold),'test':heldout,
                    'reason':'Held-out gate passed.' if enabled else 'Held-out gate failed; abstain.'}
    return {'schema':1,'signature':signature(),'domain':DOMAIN,'features':FEATURE_NAMES,'models':models,
            'data_sha256':hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),
            'notice':'Reviewed adult-reading population only. No pronunciation inference. Do not tune repeatedly against this test set.'}


def feedback_report(labels,observations,artifact):
    """Include real events that ASR never proposed, including failed inference."""
    keys=set()
    for row in observations:
        key=(row['id'],row['language'],row['profile'],row['partition'])
        if key in keys or row.get('signature')!=signature() or not isinstance(row['actual_events'],int) or row['actual_events']<0:
            raise ValueError('Duplicate, stale or invalid inference observations.')
        keys.add(key)
    for row in labels:
        if (row.get('recording_id'),row['language'],row['profile'],row['partition']) not in keys:
            raise ValueError('Labels and observations do not describe the same recordings.')
    reports={}
    for language in ('en','el'):
        for profile in ('small','medium'):
            observed=[r for r in observations if r['language']==language and r['profile']==profile and r['partition']=='test']
            candidates=[r for r in labels if r['language']==language and r['profile']==profile and r['partition']=='test' and r['kind']=='feedback']
            model=artifact['models'].get(f'{language}:feedback:{profile}',{})
            accepted=[r for r in candidates if model.get('enabled') and probability(model['weights'],r['features'])>=model['threshold']]
            tp=sum(r['label'] for r in accepted)
            actual=sum(r['actual_events'] for r in observed)
            if tp>actual:
                raise ValueError('Accepted true events exceed the human reference events.')
            reports[f'{language}:{profile}']={'recordings':len(observed),'failed_inference':sum(r['failed'] for r in observed),
                'actual_events':actual,'accepted':len(accepted),'true_positives':tp,'false_positives':len(accepted)-tp,
                'false_negatives':actual-tp,'precision':tp/len(accepted) if accepted else None,
                'recall':tp/actual if actual else None,'candidate_coverage':len(accepted)/len(candidates) if candidates else None,
                'notice':'Exact anchored text-event evaluation. Repeated words can admit multiple alignments. No pronunciation diagnosis.'}
    return reports


def load_artifact():
    try:
        a = json.loads(artifact_path().read_text(encoding='utf-8'))
        if not isinstance(a,dict):
            return None
        if a.get('schema')!=1 or a.get('signature')!=signature() or a.get('domain')!=DOMAIN or a.get('features')!=list(FEATURE_NAMES):
            return None
        if not isinstance(a.get('models'),dict):
            return None
        for model in a['models'].values():
            if not isinstance(model,dict):
                return None
            if model.get('enabled') and (len(model.get('weights',[]))!=len(FEATURE_NAMES)+1 or not np.isfinite(model['weights']).all() or not 0<=model.get('threshold',-1)<=1):
                return None
        return a
    except (OSError,ValueError,TypeError):
        return None


def routing_report(labels,observations,artifact):
    """Paired replay of both measured models; gate accuracy and full cascade cost.

    This estimates serial inference cost. Actual job latency additionally includes
    the process startup/queue measurements reported by the production queue.
    """
    reports={}
    for language in ('en','el'):
        model=artifact['models'].get(f'{language}:routing:small',{})
        grouped={}
        for row in observations:
            if row['language']==language and row['partition']=='test':
                grouped.setdefault(row['id'],{})[row['profile']]=row
        quality={r['recording_id']:r for r in labels if r['language']==language and r['partition']=='test' and r['profile']=='small' and r['kind']=='routing'}
        pairs=[]
        for identifier,profiles in grouped.items():
            if set(profiles)!={'small','medium'}:
                raise ValueError('Routing evaluation requires both models for every test recording.')
            small,medium=profiles['small'],profiles['medium']
            accepted=bool(model.get('enabled') and not small['failed'] and not small.get('warnings') and identifier in quality and probability(model['weights'],quality[identifier]['features'])>=model['threshold'])
            selected=small if accepted else medium
            cost=small['processing_seconds']+(0 if accepted else medium['processing_seconds'])
            pairs.append({'participant':medium['participant'],'words':medium['reference_words'],
                          'cascade_errors':selected['word_errors'],'medium_errors':medium['word_errors'],
                          'cascade_seconds':cost,'medium_seconds':medium['processing_seconds'],'small_accepted':accepted})
        words=sum(p['words'] for p in pairs)
        if not pairs or not words or not model.get('enabled'):
            reports[language]={'enabled':False,'reason':'No validated small model or paired held-out recordings.'}
            continue
        cascade=sum(p['cascade_errors'] for p in pairs)/words
        direct=sum(p['medium_errors'] for p in pairs)/words
        participants=sorted({p['participant'] for p in pairs})
        rng=np.random.default_rng(19)
        deltas=[]
        for _ in range(500):
            sample=[p for person in rng.choice(participants,len(participants)) for p in pairs if p['participant']==person]
            deltas.append(sum(p['cascade_errors']-p['medium_errors'] for p in sample)/sum(p['words'] for p in sample))
        upper=float(np.quantile(deltas,.975))
        cascade_p95=float(np.quantile([p['cascade_seconds'] for p in pairs],.95))
        direct_p95=float(np.quantile([p['medium_seconds'] for p in pairs],.95))
        enabled=len(participants)>=20 and upper<=.01 and cascade_p95<=.95*direct_p95
        if not enabled:
            model['enabled']=False
            model['reason']='Paired routing accuracy/latency gate failed; use medium directly.'
        reports[language]={'enabled':enabled,'paired_recordings':len(pairs),'participants':len(participants),
            'cascade_word_error_rate':cascade,'direct_medium_word_error_rate':direct,
            'wer_delta_upper_cluster_bootstrap_95':upper,'estimated_cascade_p95_seconds':cascade_p95,
            'direct_medium_p95_seconds':direct_p95,'small_accepted':sum(p['small_accepted'] for p in pairs),
            'notice':'Paired replay estimate, including small plus medium fallback cost. Queue and spawn overhead are measured separately. Single held-out promotion check; no repeated tuning.'}
    return reports


def assess(result,language,kind,difference=None):
    artifact = load_artifact()
    profile = result.get('model','').rsplit('-',1)[-1]
    model = (artifact or {}).get('models',{}).get(f'{language}:{kind}:{profile}',{})
    if not model.get('enabled'):
        return {'accepted':False,'score':None,'reason':'No validated calibration for this language, model and target.'}
    try:
        score = probability(model['weights'],features(result,difference))
        if not math.isfinite(score):
            raise ValueError('Invalid score')
        return {'accepted':score>=model['threshold'],'score':score,'threshold':model['threshold'],
                'reason':'Estimated validity, not pronunciation.'}
    except (ValueError,KeyError,TypeError):
        return {'accepted':False,'score':None,'reason':'Invalid calibration artifact.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('labels',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--observations',type=Path,required=True,help='Matching inference observations from calibration_data.py')
    args = parser.parse_args()
    labels=json.loads(args.labels.read_text(encoding='utf-8'))
    artifact = train(labels)
    observations=json.loads(args.observations.read_text(encoding='utf-8'))
    artifact['feedback_evaluation']=feedback_report(labels,observations,artifact)
    artifact['routing_evaluation']=routing_report(labels,observations,artifact)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temp = args.output.with_suffix('.tmp')
    temp.write_text(json.dumps(artifact,indent=2),encoding='utf-8')
    temp.replace(args.output)
    print(json.dumps({k:{'enabled':v['enabled'],'reason':v['reason']} for k,v in artifact['models'].items()},indent=2))


if __name__=='__main__':
    main()
