# ReadLoops

A reading practice app for adults learning English or Greek. Read a passage aloud, check the transcript against the recording, review word differences and complete an exercise. Speech recognition runs locally on the CPU.

[We're Live! ](https://manast2485-readloops.hf.space) | [Hugging Face Space](https://huggingface.co/spaces/ManasT2485/readloops)

The hosted demo keeps the original interface and uses free shared GPU inference. Progress and recordings are temporary, and daily GPU quotas apply. The local setup below runs on your own computer.

![ReadLoops English passage selection](docs/screenshots/readloops-english.png)

## What it does

- Records or imports up to two minutes of audio, with local multilingual transcription.
- Requires transcript review before comparing words. Learners can correct suggestions; transcript differences do not establish pronunciation errors.
- Saves sessions, recordings and progress in SQLite, including recovery after interrupted requests.
- Provides fixed, epsilon-greedy and LinUCB exercise selection, with separate English and Greek histories.
- Runs transcription in a bounded process queue with cancellation, retries, leases and duplicate-result protection.
- Reports request timing, job counts and worker status to a local Prometheus server.

React uses **JavaScript**. FastAPI, SQLite, faster-whisper and Prometheus run locally.

## Run with Docker

Tested on Windows with Docker Desktop's Linux engine. Docker Desktop is [free for personal use](https://docs.docker.com/subscription-billing/desktop-license/). Docker Engine and Compose on Linux are another option. This is a local application, not a public multi-user deployment.

Start Docker Desktop, then open PowerShell in the repository:

```powershell
cd C:\Users\manas\Downloads\Projects_ML\Inference\ReadLoops
docker compose up --build -d --wait
docker compose ps
```

This assumes the medium model is already installed under `models/faster-whisper-medium`. For a fresh clone, install the free model first:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -DownloadModel -Ipv4
docker compose up --build -d --wait
```

The setup script requires Python 3.11 and Node 24 with npm. On Linux, use a Python virtual environment, install `backend/requirements.lock.txt`, then run `python backend/download_model.py --profile medium` without `--ipv4`. Runtime models are deliberately excluded from Git and container images. Model download and the initial image build need internet access; running installed models does not.

| Local page | Address |
| --- | --- |
| Reading app | http://127.0.0.1:8080 |
| Prometheus targets | http://127.0.0.1:9090/targets |
| Prometheus queries | http://127.0.0.1:9090/query |
| Raw operational metrics | http://127.0.0.1:8080/metrics |
| API documentation | http://127.0.0.1:8080/docs |

Two services remain running: the app and Prometheus. A one-shot `model-init` service first copies the installed weights into a verified Linux volume. This avoids slow repeated reads through a Windows bind mount. `model-init` exiting with code 0 is expected. The app mounts the model cache read-only and runs as a non-root user.

Allow several GB of disk space for images and the model cache. The app has a four-CPU, 4 GB memory limit; Prometheus has a 512 MB limit. The tested computer has an i7-1255U and 16 GB RAM. Inference speed depends on CPU load, recording length and Docker's allocated resources. Native Windows execution is also supported.

Stop without deleting saved data:

```powershell
docker compose down
```

Do not add `--volumes` unless you intend to erase the container databases and cached models. Native `data/` and the existing pilot are separate from Docker's named volumes. Ports bind to `127.0.0.1`, and optional model-library telemetry is disabled. The standard Docker bridge provides access from your local browser.

## Native Windows setup

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -DownloadModel -Ipv4
```

Run these in separate terminals:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-backend.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-frontend.ps1
```

Use the Vite URL printed in the terminal. Native setup details and troubleshooting are in [LOCAL_SETUP.txt](docs/LOCAL_SETUP.txt). The existing enrolled pilot keeps its frozen 0.10 runtime and original interface through `backend/pilot.py`; its participant databases are not mounted into Docker.

## English and Greek

![Greek reading practice before recording](docs/screenshots/readloops-greek.png)

Each language has its own normalization, practice history and evaluation results. Greek accents and diaeresis are retained; final sigma is normalized. Practice and unseen assessments are separated, and opened assessments stay marked as seen after restart or deletion.

Each language has two practice passages and two evaluation passages. This small passage set limits how much practice and assessment the app can provide.

## Architecture

```mermaid
flowchart LR
    U[React browser interface] --> A[FastAPI]
    A --> D[(SQLite sessions and jobs)]
    S[Single CPU supervisor] --> D
    S --> W[Isolated inference process]
    M[Read-only local model cache] --> W
    W --> D
    A --> B[Fixed / epsilon greedy / LinUCB]
    P[Local Prometheus] -->|scrapes /metrics| A
```

SQLite stores each transcription job and its state. The browser can disconnect and later reconnect to the same job. A new recording or cancellation invalidates the worker's token, so a late process cannot overwrite current work. Applying a recovered transcript resets its review confirmation.

### Reinforcement learning and evaluation

The experimental policy uses a **contextual bandit with delayed feedback** to select exercise type and whether reference text is shown alongside the question. LinUCB uses a regularized linear model and an exploration bonus. In 20% of decisions, it samples uniformly from the available actions so each action retains a chance of being selected.

The reward measures the bounded change in reviewed word-difference rate on the next different practice passage in the same language. This measure has not been validated as evidence of learning. Immediate exercise correctness and final unseen assessments are excluded from training this policy.

Each experimental decision records its features, available actions, selection probabilities and policy version. Offline evaluation uses IPS, SNIPS and doubly robust estimation, with separate learners used to fit and evaluate reward estimates. Reports flag unsupported target policies, missing outcomes and too few independent learners. Repeated sessions from one learner count as one participant.

### Inference and confidence

The default is a pinned version of the multilingual medium model, running on the CPU with INT8 quantization. Routing from the small model to the medium model requires reviewed calibration data for each language and must pass accuracy and total inference-cost checks, including fallback runs. Until those checks pass, the app uses medium directly and leaves automatic confidence suggestions disabled. Learners can still edit and review the transcript before comparing words.

See [ADVANCED_ENGINEERING.txt](docs/ADVANCED_ENGINEERING.txt) for the algorithms, APIs, calibration workflow, design choices and limitations.

## Monitoring

![Prometheus targets for the live local application](docs/screenshots/prometheus-targets.png)

Prometheus scrapes every 10 seconds. Retention is bounded by seven days or 256 MB. Alerts cover unavailable scrapes, database metric failures, a missing worker lease, a persistently full queue and repeated server errors. Rules are evaluated locally; no notification service or external telemetry account is configured.

Useful PromQL queries:

```promql
up{job="readloops"}
readloops_worker_up
sum by (state) (readloops_jobs)
sum by (language) (readloops_job_retries)
readloops_inference_latency_seconds{phase="end_to_end",quantile="0.95"}
histogram_quantile(0.95, sum by (le) (rate(readloops_http_request_duration_seconds_bucket[5m])))
```

Job counts and latency quantiles are **snapshot gauges** over retained records, not lifetime counters. Latency uses up to 100 completed jobs per language; check `readloops_inference_samples` before interpreting a percentile. HTTP counters reset on process restart. HTTP labels use route templates, never raw session URLs, and scrapes are excluded from request latency.

Metrics contain no audio, transcripts, participant codes, session IDs or recording hashes. Aggregate usage and timing remain locally stored in Prometheus after an individual session is deleted, until retention expires.

## Verification

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\check.ps1
npm.cmd --prefix frontend run test:e2e
.\.venv\Scripts\python.exe scripts\verify-docker.py --with-audio --restart
```

The browser tests need the running Docker app and the optional free Chromium test browser:

```powershell
npm.cmd --prefix frontend exec -- playwright install chromium
```

The audio integration command uses previously downloaded public FLEURS clips. For a fresh checkout without those benchmark fixtures, omit `--with-audio`. The check creates and removes only its own demonstration sessions. `--restart` restarts the app container to verify persisted data.

Validate Prometheus configuration and alert behavior:

```powershell
docker compose run --rm --no-deps --entrypoint promtool prometheus check config /etc/prometheus/prometheus.yml
docker compose run --rm --no-deps -v './monitoring/alerts.test.yml:/etc/prometheus/alerts.test.yml:ro' --entrypoint promtool prometheus test rules /etc/prometheus/alerts.test.yml
```

The release checks cover session recovery, English/Greek inference, worker crashes and cancellation, SQLite migration, calibration abstention, offline-policy estimators, metric privacy, model-cache integrity, container restart persistence and browser reading flows. Results are in [reports/](reports/). Screenshot capture details are recorded in [the manifest](docs/screenshots/manifest.json). Terminal output is saved as text.

Release 0.12 checks passed: **75 backend tests, 25 frontend tests and 3 browser tests**, plus the production build, real inference in both languages, restart persistence and Prometheus rule tests. See [the release record](reports/deployment-release.json) and [captured terminal output](reports/deployment-checks.txt). Older release reports describe their own historical checks.

All README screenshots use a desktop browser at a 1440 x 1000 viewport; full-page captures can be taller. To regenerate them, use a clean Docker demonstration database with no saved learner sessions:

```powershell
npm.cmd --prefix frontend run screenshots
```

The capture script refuses pilot profiles or profiles with existing sessions. It never turns on the microphone and removes the one practice session it creates.

## Measured results and limits

The existing native CPU benchmark used 25 held-out FLEURS clips per language with the medium model. Its results, protocol deviation, model selection and limitations are preserved in [benchmark-latest.json](reports/benchmark-latest.json) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The Docker release check uses only two public clips and verifies integration; it is not a new accuracy study.

| Docker integration clip | Audio duration | Observed end-to-end time |
| --- | --- | --- |
| English | 10.56 seconds | 60.11 seconds |
| Greek | 11.04 seconds | 31.39 seconds |

These are individual runs with the medium model on the tested CPU, including queue and model startup time. They are not repeated latency benchmarks or a fair language-speed comparison. Inference is not instant. Raw values and successful restart checks are in [docker-verification.json](reports/docker-verification.json).

Learning effectiveness has not been established. Bandit simulations use synthetic data. Human-reviewed calibration data and independently reviewed pilot outcomes are still needed. Existing pilot consent does not authorize model fitting. See [PILOT_PROTOCOL.txt](docs/PILOT_PROTOCOL.txt).

## Troubleshooting and data

- **Docker engine unavailable:** start Docker Desktop with its Linux engine, then rerun Compose.
- **Model initialization fails:** install the pinned medium model first. Check `docker compose logs model-init`; keep the original files under `models/`.
- **First startup takes time:** images, dependencies and the model cache are prepared once. Later starts reuse them.
- **A transcription fails:** check its saved error, retry within the attempt limit, use a shorter recording or type the spoken words. Never delete the database to clear a queue.
- **No confidence score or OPE estimate:** expected when calibration, action support or reviewed outcomes are insufficient.
- **Ports already used:** set `$env:READLOOPS_PORT='8088'` or `$env:PROMETHEUS_PORT='9098'` before running Compose.
- **Back up Docker data:** run `docker compose exec app python backend/backup.py`, then `docker compose cp app:/app/data/backups ./data/docker-backups`. These backups contain private data and stay ignored by Git.

Project code is MIT licensed. Models, fonts, libraries and benchmark data have their own terms, documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). No model weights, recordings, local databases or participant data belong in a public commit.
