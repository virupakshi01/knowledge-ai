# syntax=docker/dockerfile:1
# One image for both the API and the Celery worker; docker-compose picks the command.
# Multi-stage: stage 1 installs dependencies, stage 2 copies only what's needed to run.

# ---------- stage 1: build the virtual environment ----------
FROM python:3.13-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /src
# Dependencies first, code later: Docker caches this layer, so changing your code doesn't
# re-download every package. A placeholder app/ lets pip read pyproject.toml; the project
# itself is removed again, because the real code is copied in stage 2.
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py \
    && pip install . \
    && pip uninstall --yes knowledge-ai

# ---------- stage 2: the image that runs ----------
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Run as an ordinary user, not root: a bug in the app can't take over the container.
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser migrations ./migrations
COPY --chown=appuser:appuser app ./app
# Uploaded files. docker-compose mounts a volume here, shared by the API and the worker.
RUN mkdir storage && chown appuser:appuser storage

USER appuser
EXPOSE 8000

# The API. The worker overrides this with: celery -A app.worker worker ...
# --proxy-headers: trust X-Forwarded-* from nginx / the cloud load balancer in front.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
