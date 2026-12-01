"""One-time, anonymous download of the pinned MIT-licensed multilingual base model."""
import os
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"

from huggingface_hub import snapshot_download
from speech import MODEL_DIR, MODEL_ID, MODEL_REVISION, REQUIRED_FILES

if __name__ == "__main__":
    print(f"Downloading {MODEL_ID} at {MODEL_REVISION} (about 148 MB).")
    snapshot_download(repo_id=MODEL_ID, revision=MODEL_REVISION, local_dir=MODEL_DIR, allow_patterns=[*REQUIRED_FILES, "README.md"], token=False)
    if not all((MODEL_DIR / name).is_file() for name in REQUIRED_FILES):
        raise RuntimeError("Download incomplete. Run this command again to resume.")
    print(f"Model ready at {MODEL_DIR}. Runtime transcription is offline.")
