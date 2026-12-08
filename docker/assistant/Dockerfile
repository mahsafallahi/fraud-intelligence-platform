# Regulation assistant (Phase 9): POST /ask behind the security layer.
#
# Build from the project root (step A9, Docker gate):
#   docker build -f docker/assistant/Dockerfile -t fraud-assistant:dev .
# Run through compose (profile "assistant"): the index and the key store are mounted
# read-only; Ollama stays on the host and is reached at host.docker.internal:11434.
#
# Same pinned base image as fraud-api. No secrets and no card data in this image or process.
FROM python:3.14.6-slim-trixie@sha256:7bec7ddcddeff7975d6ba9b4be7dd6f6b2f55e7491539145e2978f7f97ce9144

# Every package pinned with its wheel hash; no dependency resolution at build time
COPY requirements-assistant.lock /tmp/requirements-assistant.lock
RUN pip install --no-cache-dir --only-binary=:all: --no-deps --require-hashes \
      -r /tmp/requirements-assistant.lock \
 && rm /tmp/requirements-assistant.lock

WORKDIR /app
# Only the code /ask imports, the prompts, the corpus manifest and the frozen-index pin
COPY src/__init__.py src/
COPY src/rag/ src/rag/
COPY src/security/ src/security/
COPY src/assistant/ src/assistant/
COPY data/rag/corpus_manifest.json data/rag/corpus_manifest.json
COPY data/rag/eval/preregistration.json data/rag/eval/preregistration.json

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UVICORN_WORKERS=1 \
    RAG_INDEX_DIR=/app/data/rag/index \
    KEY_STORE_PATH=/data/security/api_keys.json

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4).status == 200 else 1)"]

CMD ["uvicorn", "src.assistant.app:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--no-access-log"]
