"""Run a real local transcription through the API using a supplied audio file.

Example: .venv\Scripts\python.exe backend\verify_speech.py verification-audio\english.wav en
This is an integration check, not a learner accuracy benchmark.
"""
import argparse
import json
import os
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

from fastapi.testclient import TestClient
from main import app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("language", choices=("en", "el"))
    args = parser.parse_args()
    with TestClient(app) as client:
        response = client.post(f"/api/transcribe?language={args.language}", content=args.audio.read_bytes(), headers={"Content-Type": "application/octet-stream"})
        print(json.dumps({"status": response.status_code, "result": response.json()}, ensure_ascii=False, indent=2))
        if response.status_code != 200 or not response.json().get("text"):
            raise SystemExit(1)
