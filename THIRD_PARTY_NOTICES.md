# Speech model and font notices

ReadLoops uses free local software. Model and dataset choices are reviewed before download.

- faster-whisper 1.2.1: MIT. https://github.com/SYSTRAN/faster-whisper
- Multilingual Whisper base, converted by Systran: MIT. https://huggingface.co/Systran/faster-whisper-base
- Pinned model revision: `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`.
- Model download: about 148 MB. Runtime uses CPU INT8, at most four CPU threads, and one concurrent transcription. Intel Iris Xe is not used as a CUDA GPU.
- Nunito and Noto Sans: SIL Open Font License 1.1. Original license files are distributed in their Fontsource packages.
- Python dependencies retain their own package license notices. See the pinned requirements and installed distribution metadata.

The practice passages, held-out passages, text test cases, and SVG artwork are original project content. No external speech dataset is downloaded. Greek content is an initial draft requiring fluent-speaker review before a pilot. The held-out set is small and not a validated assessment.

The model can hallucinate text or transcribe a learner's words incorrectly. Comparison results describe text differences, not pronunciation, ability, or a diagnosis. Language normalization preserves Greek accents and diaeresis. English contractions are preserved rather than expanded by guesswork.

Recordings are sent only to the local backend for the requested transcription, processed in memory, and not deliberately written to disk or sent to a cloud service. The application holds sessions in memory until the tab is refreshed. Database persistence belongs to phase 5.
