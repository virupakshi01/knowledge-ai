"""The background worker: runs slow AI jobs (summaries, search indexing) outside the API.

How it fits together:

    API (upload) ──enqueue──► Redis (the queue) ──► Celery worker ──► process_document()
                                                                       writes to Postgres

The API answers the upload at once; the worker picks the job up a moment later. If the
worker is busy, jobs wait in Redis; if it crashes mid-job, Redis hands the job out again.

Start a worker (from the backend folder, so it finds .env and the storage folder):

    celery -A app.worker worker --loglevel=info --pool=solo      # Windows
    celery -A app.worker worker --loglevel=info --concurrency=2  # Linux / macOS / Docker
"""

import logging
import uuid

from celery import Celery
from kombu.exceptions import OperationalError

from app.ai.client import get_ai_client
from app.ai.embeddings import get_embedder
from app.core.config import settings
from app.db.session import get_session_factory
from app.services.processing import process_document
from app.services.storage import get_storage

logger = logging.getLogger(__name__)

celery_app = Celery("knowledge_ai", broker=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    # Results are written to Postgres by the job itself; Celery doesn't need to keep them.
    task_ignore_result=True,
    # Remove a job from the queue only after it finished, and re-queue it if the worker
    # died halfway. Safe here: process_document can run twice (it checks the version).
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # AI jobs are slow: each worker process takes one job at a time instead of hoarding.
    worker_prefetch_multiplier=1,
    # Fail fast instead of hanging when Redis is down (the API then falls back, see below).
    broker_connection_timeout=3,
    broker_connection_retry_on_startup=True,
)


class QueueUnavailable(Exception):
    """Redis couldn't be reached, so the job wasn't queued."""


@celery_app.task(name="documents.process")
def process_document_task(document_id: str) -> None:
    """Summarize and index one document. Arguments are plain strings: they travel as JSON."""
    ai = get_ai_client()
    if ai is None:  # AI turned off since the job was queued
        logger.info("AI is off; skipping document %s", document_id)
        return
    process_document(
        uuid.UUID(document_id),
        session_factory=get_session_factory(),
        storage=get_storage(),
        ai=ai,
        embedder=get_embedder(),
    )


def enqueue_processing(document_id: uuid.UUID) -> None:
    """Put a processing job on the queue. Raises QueueUnavailable if Redis is down."""
    try:
        # retry=False: don't keep retrying the connection while the user waits for a reply.
        process_document_task.apply_async(args=[str(document_id)], retry=False)
    except (OperationalError, OSError) as exc:
        raise QueueUnavailable(str(exc)) from exc
