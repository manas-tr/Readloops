"""One-time, anonymous download of a pinned MIT-licensed multilingual model."""
import os
import argparse
import shutil
import hashlib
import json
import subprocess
from pathlib import Path
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ['HF_HUB_DOWNLOAD_TIMEOUT'] = '120'
os.environ['HF_HUB_ETAG_TIMEOUT'] = '30'

from huggingface_hub import snapshot_download
from speech import REQUIRED_FILES
from model_profiles import PROFILES, DEFAULT_PROFILE


def download_ipv4(profile, destination):
    """Use Windows curl when IPv6 stalls. Verify pinned Hub hashes before install."""
    curl = shutil.which('curl.exe') or shutil.which('curl')
    if not curl:
        raise RuntimeError('curl is unavailable. Omit --ipv4 to use huggingface_hub.')
    command = [curl, '-4', '--fail', '--location', '--silent', '--show-error', '--connect-timeout', '15', '--retry', '3']
    url = f"https://huggingface.co/api/models/{profile['id']}/tree/{profile['revision']}"
    entries = json.loads(subprocess.check_output([*command, '--max-time', '90', url]))
    allowed = {*REQUIRED_FILES, 'README.md'}
    entries = [entry for entry in entries if entry['path'] in allowed]
    if not set(REQUIRED_FILES).issubset({entry['path'] for entry in entries}):
        raise RuntimeError('Pinned model metadata is incomplete.')
    destination.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        target = destination / entry['path']
        def verified(path):
            if not path.is_file() or path.stat().st_size != entry['size']:
                return False
            digest = hashlib.sha256() if 'lfs' in entry else hashlib.sha1(f"blob {entry['size']}\0".encode())
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            return digest.hexdigest() == (entry['lfs']['oid'] if 'lfs' in entry else entry['oid'])
        if verified(target):
            continue
        partial = target.with_suffix(target.suffix + '.download')
        if not verified(partial):
            url = f"https://huggingface.co/{profile['id']}/resolve/{profile['revision']}/{entry['path']}"
            print(f"Fetching {entry['path']}: {entry['size'] / 1e6:.1f} MB", flush=True)
            subprocess.run([*command, '--max-time', '1800', '--continue-at', '-', '--output', str(partial), url], check=True)
        if not verified(partial):
            raise RuntimeError(f"Hash verification failed for {entry['path']}; the model was not installed.")
        partial.replace(target)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=PROFILES, default=DEFAULT_PROFILE)
    parser.add_argument('--ipv4', action='store_true', help='Use curl over IPv4 if the normal download stalls.')
    args = parser.parse_args()
    profile = PROFILES[args.profile]
    root = Path(__file__).resolve().parents[1]
    destination = root / 'models' / f'faster-whisper-{args.profile}'
    if shutil.disk_usage(root).free < profile['download_mb'] * 2 * 1024**2:
        raise RuntimeError('Insufficient free disk space for the download and temporary files.')
    print(f"Downloading {profile['id']} at {profile['revision']} (about {profile['download_mb']} MB).", flush=True)
    if args.ipv4:
        download_ipv4(profile, destination)
    else:
        snapshot_download(repo_id=profile['id'], revision=profile['revision'], local_dir=destination, allow_patterns=[*REQUIRED_FILES, "README.md"], token=False, max_workers=2)
    if not all((destination / name).is_file() for name in REQUIRED_FILES):
        raise RuntimeError("Download incomplete. Run this command again to resume.")
    print(f"Model ready at {destination}. Runtime transcription is offline.")
