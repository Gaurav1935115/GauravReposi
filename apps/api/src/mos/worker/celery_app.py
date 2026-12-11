"""Celery app. Runs as hosted workers + a single beat instance (never on a laptop)."""

from celery import Celery

from mos.config import get_settings

settings = get_settings()
app = Celery("mos", broker=settings.redis_url, backend=settings.redis_url)
app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_retry_delay=30,
    timezone="Asia/Kolkata",
    enable_utc=True,
    beat_schedule={
        "heartbeat": {"task": "mos.worker.tasks.heartbeat", "schedule": 300.0},
        "schedule-due-syncs": {"task": "mos.worker.tasks.schedule_due_syncs", "schedule": 300.0},
    },
)
app.autodiscover_tasks(["mos.worker"])
