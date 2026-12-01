"""ReadLoops local API. Run with the project's virtual environment."""

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="ReadLoops", version="0.1.0")


class HealthResponse(BaseModel):
    """The documented response used by the frontend connection check."""

    status: str
    service: str
    version: str


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Confirm that the local API is reachable. No learner data is collected."""
    return HealthResponse(status="ok", service="readloops", version=app.version)
