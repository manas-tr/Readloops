"""Copy existing free weights into Linux storage; no downloads or learner data.

Windows bind-mounted model reads can dominate cold inference. The app mounts
this verified cache read-only. Only this one-shot initializer can update it.
"""
import hashlib
import json
from pathlib import Path
import sys
from model_profiles import PROFILES

FILES=('config.json','model.bin','tokenizer.json','vocabulary.txt')


def digest(path):
    result=hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda:file.read(8*1024*1024),b''):
            result.update(chunk)
    return result.hexdigest()


def prepare(source,destination):
    if not all((source/'faster-whisper-medium'/name).is_file() for name in FILES):
        raise ValueError('Install the free medium model with backend/download_model.py --profile medium before docker compose up.')
    for profile in ('small','medium'):
        original=source/('faster-whisper-'+profile)
        if not all((original/name).is_file() for name in FILES):
            continue
        target=destination/original.name
        target.mkdir(parents=True,exist_ok=True)
        marker=target/'readloops-cache.json'
        try: previous=json.loads(marker.read_text(encoding='utf-8'))
        except (OSError,ValueError):previous={}
        records={}
        for name in FILES:
            src,dst=original/name,target/name
            stamp={'bytes':src.stat().st_size,'mtime_ns':src.stat().st_mtime_ns}
            old=previous.get('files',{}).get(name,{})
            if old.get('source')==stamp and dst.is_file() and dst.stat().st_size==stamp['bytes'] and digest(dst)==old.get('sha256'):
                records[name]=old
                continue
            print(f'Caching {profile}/{name} in Linux storage...',flush=True)
            temporary=dst.with_suffix(dst.suffix+'.partial')
            checksum=hashlib.sha256()
            with src.open('rb') as read,temporary.open('wb') as write:
                for chunk in iter(lambda:read.read(8*1024*1024),b''):
                    write.write(chunk);checksum.update(chunk)
            if temporary.stat().st_size!=stamp['bytes'] or digest(temporary)!=checksum.hexdigest():
                raise ValueError('Model cache verification failed. Keep the original weights and retry.')
            temporary.replace(dst)
            records[name]={'source':stamp,'sha256':checksum.hexdigest()}
        pending=marker.with_suffix('.tmp')
        pending.write_text(json.dumps({'profile':profile,'revision':PROFILES[profile]['revision'],'files':records},indent=2),encoding='utf-8')
        pending.replace(marker)
        print(f'{profile}: verified local model cache ready.',flush=True)


if __name__=='__main__':
    prepare(Path(sys.argv[1]),Path(sys.argv[2]))
