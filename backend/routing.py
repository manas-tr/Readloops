"""CPU small-to-medium cascade. Unvalidated languages go directly to medium."""
import hashlib
import json
from time import perf_counter
import speech
from calibration import assess,artifact_path,load_artifact,signature
from scoring import align


def configuration(pilot=False):
    artifact = load_artifact()
    return {'version':'cascade-v1','signature':signature(),'pilot':pilot,
            'calibration_sha256':hashlib.sha256(json.dumps(artifact,sort_keys=True).encode()).hexdigest() if artifact else None,
            'pilot_profile':speech.MODEL_ID.rsplit('-',1)[-1] if pilot else None}


def transcribe(data,language,config=None):
    started = perf_counter()
    config = config or configuration()
    if config!=configuration(config['pilot']):
        raise speech.SpeechError('Configuration changed. Start a new transcription job.',409)
    artifact = load_artifact()
    small = (artifact or {}).get('models',{}).get(f'{language}:routing:small',{})
    use_small = not config['pilot'] and small.get('enabled',False)
    attempts,result = [],None
    if use_small:
        speech.configure_model('small')
        try:
            result = speech.transcribe(data,language)
            confidence = assess(result,language,'routing')
            attempts.append({'profile':'small','seconds':result['processing_seconds'],'accepted':confidence['accepted']})
            if result['warnings'] or not confidence['accepted']:
                result = None
        except speech.SpeechError as exc:
            if exc.status==413:
                raise
            attempts.append({'profile':'small','accepted':False,'error':str(exc)})
    if result is None:
        speech.configure_model(config['pilot_profile'] if config['pilot'] else 'medium')
        result = speech.transcribe(data,language)
        attempts.append({'profile':result['model'].rsplit('-',1)[-1],'seconds':result['processing_seconds'],'accepted':False})
    return {**result,'processing_seconds':round(perf_counter()-started,3),'routing':{
        'version':config['version'],'attempts':attempts,'used_cascade':use_small,
        'reason':'Validated cascade; review required.' if use_small else 'Direct medium: no validated fast route, or fixed pilot protocol.'},
        'confidence':assess(result,language,'routing')}


def suggestions(result,reference,language):
    raw = align(reference,result['text'],language)
    shown,withheld = [],0
    for d in raw['differences']:
        confidence = assess(result,language,'feedback',d)
        if confidence['accepted']:
            shown.append({**d,'confidence':confidence})
        else:
            withheld += 1
    return {'suggestions':shown,'withheld':withheld,'candidates':len(raw['differences']),
            'notice':'Automatic suggestions can still be wrong. Review and correct the transcript to compare all words. No pronunciation judgment.'}
