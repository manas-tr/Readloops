"""Build auditable calibration labels from independently reviewed recordings.

Manifest entries: id, participant, language, partition, audio (relative path),
audio_sha256, reference, human_transcript, reviewer, reviewed=true,
authorized_for_calibration=true. Never read an existing pilot export as consent.
Human transcripts must be completed before running this command, without ASR.
"""
import argparse
from collections import Counter
import hashlib
import json
from time import perf_counter
from pathlib import Path
from calibration import DOMAIN,features,signature,train
from scoring import align,tokenize
from text_metrics import errors
from speech import configure_model,transcribe,SpeechError
from pilot_analysis import event_counts


def prepare(manifest,base,infer=transcribe):
    rows,observations = [],[]
    participants,audios,ids = {},{},set()
    # Validate the entire manifest before the first expensive inference.
    for item in manifest:
        if item['language'] not in ('en','el') or item['partition'] not in ('train','calibration','test'):
            raise ValueError('Declare language and split before inference.')
        if item.get('reviewed') is not True or item.get('authorized_for_calibration') is not True or not item.get('reviewer'):
            raise ValueError('Explicit review and calibration authorization required for each recording.')
        if not item.get('participant') or item['id'] in ids:
            raise ValueError('Use unique recording IDs and nonempty participant codes.')
        ids.add(item['id'])
        for field in ('reference','human_transcript'):
            if not tokenize(item[field],item['language']) or len(tokenize(item[field],item['language']))>500:
                raise ValueError('References and human transcripts must contain 1-500 words.')
        data=(base/item['audio']).resolve().read_bytes()
        digest=hashlib.sha256(data).hexdigest()
        if digest!=item['audio_sha256']:
            raise ValueError('Recording checksum changed after review.')
        for groups,key in ((participants,item['participant']),(audios,digest)):
            if key in groups and groups[key]!=item['partition']:
                raise ValueError('Participant or audio leakage across partitions.')
            groups[key]=item['partition']
    for item in manifest:
        data=(base/item['audio']).resolve().read_bytes()
        for profile in ('small','medium'):
            configure_model(profile)
            common={key:item[key] for key in ('participant','language','partition','reviewer','reviewed','authorized_for_calibration','audio_sha256')}
            common.update(profile=profile,signature=signature(),domain=DOMAIN,recording_id=item['id'])
            observation={'id':item['id'],'profile':profile,'language':item['language'],'partition':item['partition'],'signature':signature(),
                         'participant':item['participant'],'reference_words':len(tokenize(item['human_transcript'],item['language'])),
                         'actual_events':sum(event_counts(item['reference'],item['human_transcript'],item['language']).values())}
            started=perf_counter()
            try:
                result=infer(data,item['language'])
            except SpeechError as exc:
                observations.append({**observation,'failed':True,'error':str(exc),'missed_events':observation['actual_events'],
                                     'word_errors':observation['reference_words'],'processing_seconds':perf_counter()-started,'warnings':[]})
                continue
            metric=errors(item['human_transcript'],result['text'],item['language'])
            wer=metric['word_errors']/metric['reference_words']
            rows.append({**common,'id':f"{item['id']}:{profile}:routing",'kind':'routing','features':features(result),'label':int(wer<=.10)})
            gold=event_counts(item['reference'],item['human_transcript'],item['language'])
            raw=align(item['reference'],result['text'],item['language'])
            additions=0
            for d in raw['differences']:
                boundary=int(d['id'])-additions if d['kind']=='added' else d['reference_index']
                expected=' '.join(w[1] for w in tokenize(d['expected'],item['language']))
                heard=' '.join(w[1] for w in tokenize(d['heard'],item['language']))
                key=(d['kind'],boundary,expected,heard)
                label=int(gold[key]>0)
                if label: gold[key]-=1
                additions+=d['kind']=='added'
                rows.append({**common,'id':f"{item['id']}:{profile}:feedback:{d['id']}",'kind':'feedback','features':features(result,d),'label':label})
            observations.append({**observation,'failed':False,
                                 'word_errors':metric['word_errors'],'reference_words':metric['reference_words'],
                                 'processing_seconds':result['processing_seconds'],'audio_seconds':result['audio_seconds'],
                                 'warnings':result.get('warnings',[]),
                                 'actual_events':sum(event_counts(item['reference'],item['human_transcript'],item['language']).values()),
                                 'missed_events':sum(gold.values())})
    return rows,observations


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    rows,observations=prepare(json.loads(args.manifest.read_text(encoding='utf-8')),args.manifest.parent)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'labels.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    (args.output/'observations.json').write_text(json.dumps(observations,indent=2),encoding='utf-8')
    print(f'Prepared {len(rows)} reviewed labels and {len(observations)} inference observations. No calibration activated.')


if __name__=='__main__': main()
