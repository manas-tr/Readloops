# Speech model and font notices

ReadLoops uses free local software. Model and dataset choices are reviewed before download.

- faster-whisper 1.2.1: MIT. https://github.com/SYSTRAN/faster-whisper
- Multilingual Whisper base, converted by Systran: MIT. https://huggingface.co/Systran/faster-whisper-base
- Pinned model revision: `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`.
- Model download: about 148 MB. Runtime uses CPU INT8, at most four CPU threads, and one concurrent transcription. Intel Iris Xe is not used as a CUDA GPU.
- Evaluated multilingual Whisper small: MIT, approximately 486 MB, revision `536b0662742c02347bc0e980a01041f333bce120`. https://huggingface.co/Systran/faster-whisper-small
- Evaluated multilingual Whisper medium: MIT, approximately 1.53 GB, revision `08e178d48790749d25932bbc082711ddcfdfbc4f`. https://huggingface.co/Systran/faster-whisper-medium
- `backend/model_profiles.py` declares the default selected on development clips. `READLOOPS_MODEL=base`, `small`, or `medium` can override it before starting the backend. Only an installed local model is loaded; inference never downloads weights. All profiles use the same CPU INT8 configuration.
- Nunito and Noto Sans: SIL Open Font License 1.1. Original license files are distributed in their Fontsource packages.
- Python dependencies retain their own package license notices. See the pinned requirements and installed distribution metadata.

The practice passages, held-out passages, text test cases, and SVG artwork are original project content. Speech benchmarks use FLEURS recordings (Google, 2022), under CC BY 4.0: https://huggingface.co/datasets/google/fleurs . The converted dataset revision is `168de341b3db6859a9bac1c50a2ef5e3b47647e0`. The original five clips per language are retained as historical diagnostics. A frozen additional sample contains 10 development and 25 holdout clips per language. These are local partitions of the official test split, not the official development split. Sentence IDs are disjoint across local partitions and both languages, and all previously inspected sentence IDs are excluded. Row indices, references, audio SHA-256 checksums, attribution, and the selection rule are committed in `reports/evaluation-protocol.json`. Selection happens only on development outcomes. `reports/model-selection.json` records the decision and source report hashes; `reports/reliability-comparison.json` compares the original and updated pipelines on paired holdout clips. Full upstream parquet shards are cached locally because row groups prevent efficient small downloads. Corpus files are excluded from Git. Greek authored content still needs fluent-speaker review before a pilot. These public recordings are not learner-error labels or a validated assessment.

The model can hallucinate text or transcribe a learner's words incorrectly. Comparison results describe text differences, not pronunciation, ability, or a diagnosis. Language normalization preserves Greek accents and diaeresis. English contractions are preserved rather than expanded by guesswork.

Quiet audio is boosted with bounded gain before speech detection; silence and constant signals are rejected. This does not distinguish speech from every kind of noise. All speech transcripts require learner confirmation against the recording before word comparison. Editing words resets confirmation. Decoder warnings are uncalibrated indicators, not probabilities or evidence of reading mistakes. No passage or expected words are supplied as model prompts. Neither spelling nor accent differences are interpreted as pronunciation errors.

Reproduce locally from the project PowerShell terminal:

```powershell
.\.venv\Scripts\python.exe backend\download_model.py --profile small --ipv4
.\.venv\Scripts\python.exe backend\download_model.py --profile medium --ipv4
.\.venv\Scripts\python.exe backend\prepare_benchmark.py
.\.venv\Scripts\python.exe backend\prepare_reliability.py
.\.venv\Scripts\python.exe backend\benchmark.py --partition development --profile base --repetitions 1 --output benchmark-development-base.json
.\.venv\Scripts\python.exe backend\benchmark.py --partition development --profile small --repetitions 1 --output benchmark-development-small.json
.\.venv\Scripts\python.exe backend\benchmark.py --partition development --profile medium --repetitions 1 --output benchmark-development-medium.json
.\.venv\Scripts\python.exe backend\compare_benchmarks.py select --prefer-accuracy
.\.venv\Scripts\python.exe backend\benchmark.py --partition holdout --baseline --output benchmark-holdout-original.json
.\.venv\Scripts\python.exe backend\benchmark.py --partition holdout
.\.venv\Scripts\python.exe backend\compare_benchmarks.py summarize
```

The IPv4 option uses Windows curl and verifies file sizes and the pinned Hub file hashes before installing. It needs no login. Omit it to use huggingface_hub on another system. The base model must also be installed to reproduce its baseline (`backend/download_model.py --profile base`). Fresh installations first install the pinned runtime and development requirements. Timing varies with CPU load and thermal state; do not run inference benchmarks in parallel. The final comparison uses one model-cold call per language followed by one warm run per clip; extra repetitions, if requested, are not independent accuracy samples. These results do not establish that the selected model is universally best, that word suggestions identify actual learner mistakes, or that the exercise policy improves learning.

The original development speed criterion chose small. Before holdout inference, the default was changed to medium to prioritize the user's request for best results: medium had materially better Greek development WER but a p95 real-time factor of 2.089, just above the original limit of 2. This is an explicit protocol deviation, not a claim that medium passed that limit. The original frozen protocol and `reports/model-selection-speed.json` remain available alongside the accuracy-first decision. A short recording can take tens of seconds on this CPU, and longer recordings can take several minutes. Use the small profile when response time matters more than the measured accuracy tradeoff.

Session drafts, recordings, decisions, first answers, and results are saved to local SQLite for recovery. They are never sent to a cloud inference service. Browser storage retains pending text drafts during connection failures. Progress provides deletion controls; previously created backups may retain deleted data. A minimal exposure record remains for deleted evaluation sessions to prevent them from being presented as unseen again. This is a single local learner profile, not a multi-user service.

SQLModel uses MIT. Apache Arrow (pyarrow) uses Apache-2.0; psutil uses BSD-3-Clause. Benchmark libraries are development tools. The original epsilon-greedy policy uses exercise correctness and remains available for the frozen pilot. The newer experimental policy adds LinUCB and a delayed, reviewed next-passage word-difference proxy. Both keep language-separated statistics; neither reward establishes learning improvement. Synthetic policy results are separate from real learner data and must not be treated as evidence of effectiveness.

The optional adult feasibility pilot uses separate local participant databases and a local consent/allocation registry under `data/pilot`. No participant names or birth dates are requested. Audio can still identify a person. Consent is entered interactively by a consenting adult, not inferred from testing. Pilot draft recovery uses temporary browser tab storage; close participant tabs when finishing or withdrawing. The withdrawal command removes that participant's database, review exports, and optional usability answers, while retaining minimal allocation/withdrawal metadata. Separate backups and shared exports need organiser attention. Retention is 90 days with an explicit purge command; no scheduled deletion service is installed. Ordinary personal practice retains its existing local browser recovery behavior. See `docs/PILOT_PROTOCOL.txt` for the locked feasibility design, consent process, missing-data treatment, and limitations. Generated aggregate results are private by default and no real outcomes are fabricated.


## Local deployment and browser verification

- Prometheus 3.16.0 and prometheus-client 0.26.0: Apache-2.0. [Prometheus license](https://github.com/prometheus/prometheus/blob/v3.16.0/LICENSE), [Python client license](https://github.com/prometheus/client_python/blob/v0.26.0/LICENSE).
- Docker Compose: Apache-2.0. Docker Desktop has its own subscription terms and is free for this personal project; it is not described as universally free for every organisation. [Docker Desktop terms](https://docs.docker.com/subscription-billing/desktop-license/). No paid Docker features, registry account or hosted service are required here.
- Playwright 1.65.2: Apache-2.0. [Playwright license](https://github.com/microsoft/playwright/blob/v1.65.2/LICENSE). Its optional Chromium test browser is downloaded through Playwright and retains its bundled third-party notices.
- The Node and Python base images and their operating-system packages retain their respective licenses. Image digests and locked dependencies are recorded in the Dockerfile, Compose configuration and package lockfiles.

The README uses three genuine desktop browser screenshots at a 1440 x 1000 viewport, with full-page capture where needed. No pilot profile, participant audio or participant results were used. The Greek screenshot uses a temporary practice session that was removed after capture. Terminal checks are saved as real text output because the desktop window-capture tool could not initialize; no terminal screenshot was fabricated.
