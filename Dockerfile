# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    READLOOPS_DB=/app/data/readloops.sqlite3 READLOOPS_SERVE_FRONTEND=1 \
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 ORT_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=4
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 readloops \
    && useradd --uid 10001 --gid 10001 --no-create-home readloops \
    && mkdir -p /app/data /app/models /app/model-cache \
    && chown readloops:readloops /app/data /app/model-cache
COPY backend/requirements.lock.txt /app/backend/requirements.lock.txt
RUN pip install --only-binary=:all: -r backend/requirements.lock.txt && pip check
COPY backend/ /app/backend/
COPY reports/ /app/reports/
COPY --from=frontend /build/dist /app/frontend/dist
RUN chown readloops:readloops /app/models
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=4 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=4)" || exit 1
CMD ["python","-m","uvicorn","main:app","--app-dir","backend","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
