"""Local reading sessions, language-specific comparison, and private audio inference."""
from typing import Literal
from sessions import router
from database import engine
from sqlalchemy.exc import SQLAlchemyError
from fastapi.responses import JSONResponse
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from content import BY_ID, PASSAGES, public_passage
from scoring import align, tokenize
from speech import MAX_BYTES, SpeechError, model_status, transcribe
from pilot_runtime import participant, status as pilot_status, guard_passage

app = FastAPI(title="ReadLoops", version="0.10.0")
app.include_router(router)


@app.middleware('http')
async def check_pilot_consent(request, call_next):
    try:
        await run_in_threadpool(participant)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail})
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "The local database is unavailable or busy. Your browser draft is retained. Retry shortly; do not delete the database."})
Language = Literal["en", "el"]


@app.get("/api/health")
def health():
    engine()
    return {"status": "ok", "service": "readloops", "version": app.version, "speech": model_status(), "pilot": pilot_status()}


@app.get("/api/passages")
def list_passages(language: Language, split: Literal["practice", "evaluation"] = "practice"):
    pilot = pilot_status()
    return [{"id": p["id"], "title": p["title"], "language": p["language"], "split": p["split"], "word_count": len(tokenize(p["text"], language))} for p in PASSAGES if p["language"] == language and p["split"] == split and (pilot is None or (pilot['next'] and p['id'] == pilot['next']['passage_id']))]


def get_passage(passage_id):
    if passage_id not in BY_ID:
        raise HTTPException(404, "This passage was not found. Choose another passage.")
    guard_passage(passage_id)
    return BY_ID[passage_id]


@app.get("/api/passages/{passage_id}")
def read_passage(passage_id: str):
    return public_passage(get_passage(passage_id))


class ComparisonRequest(BaseModel):
    passage_id: str
    transcript: str = Field(min_length=1, max_length=6000)
    source: Literal['manual', 'speech', 'speech-edited'] = 'manual'
    transcript_reviewed: bool = False


@app.post("/api/compare")
def compare(body: ComparisonRequest):
    if body.source.startswith('speech') and not body.transcript_reviewed:
        raise HTTPException(422, 'Check the transcript against your recording before comparing words.')
    passage = get_passage(body.passage_id)
    try:
        return align(passage["text"], body.transcript, passage["language"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class AnswerRequest(BaseModel):
    passage_id: str
    choice: int = Field(ge=0, le=2)


@app.post("/api/exercise")
def check_answer(body: AnswerRequest):
    exercise = get_passage(body.passage_id)["exercise"]
    return {"correct": body.choice == exercise["answer"], "answer": exercise["answer"], "explanation": exercise["explanation"]}


@app.post("/api/transcribe")
async def transcribe_audio(request: Request, language: Language):
    # Raw binary upload avoids retaining multipart audio on disk.
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Audio must be smaller than 12 MB.")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "Choose or record some audio first.")
    try:
        return await run_in_threadpool(transcribe, bytes(data), language)
    except SpeechError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
