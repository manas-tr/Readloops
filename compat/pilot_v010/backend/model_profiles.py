"""Explicit MIT-licensed multilingual models. No downloads during a session."""
PROFILES = {
    'base': {'id': 'Systran/faster-whisper-base', 'revision': 'ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66', 'download_mb': 148},
    'small': {'id': 'Systran/faster-whisper-small', 'revision': '536b0662742c02347bc0e980a01041f333bce120', 'download_mb': 486},
    'medium': {'id': 'Systran/faster-whisper-medium', 'revision': '08e178d48790749d25932bbc082711ddcfdfbc4f', 'download_mb': 1530},
}
# Selected with development data only, never from holdout outcomes.
DEFAULT_PROFILE = 'medium'
