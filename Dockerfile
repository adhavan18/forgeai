# forgeai console. works as-is on hugging face spaces (docker sdk, port 7860), render, fly or any container host.
# secrets come from the environment: GROQ_API_KEY (or another provider key), FORGE_UI_BUILD_PASSCODE, FORGE_TOKEN_SECRET.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HUB_DISABLE_TELEMETRY=1
RUN useradd -m -u 1000 app
WORKDIR /app

COPY requirements-server.txt .
RUN pip install -r requirements-server.txt

COPY --chown=app:app forgeai ./forgeai
COPY --chown=app:app prompts ./prompts
COPY --chown=app:app web ./web
COPY --chown=app:app data ./data
COPY --chown=app:app runs ./runs

RUN mkdir -p /app/.cache && chown -R app:app /app
USER app
# bake the embedding model into the image so the first chat isn't a 100 MB download
RUN python -c "from forgeai.retrieval import _embedder; assert _embedder() is not None"

EXPOSE 7860
CMD ["sh", "-c", "uvicorn forgeai.server:app --host 0.0.0.0 --port ${PORT:-7860}"]
