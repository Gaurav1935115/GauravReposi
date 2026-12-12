"""Celery app. Runs as hosted workers + a single beat instance (never on a laptop)."""

from celery import Celery
from celery.schedules import crontab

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
        # Hourly at :05, ahead of dbt at :20. Cheap (one request, ~150 rows); picks up the ECB's ~16:00 CET
        # publication within the hour and loads full history on the first run after a deploy.
        "fx-refresh": {"task": "mos.worker.tasks.fx_refresh", "schedule": crontab(minute=5)},
        # Daily after the 07:20 dbt run, so the rules see yesterday's Ads and Shopify data.
        "recommendations": {
            "task": "mos.worker.tasks.run_recommendations",
            "schedule": crontab(hour=7, minute=45),
        },
        # AI Visibility: tracked prompts on each assistant, Mondays 08:30 IST (capped per brand per month).
        "ai-answers-weekly": {
            "task": "mos.worker.tasks.ai_answers_weekly",
            "schedule": crontab(hour=8, minute=30, day_of_week=1),
        },
        "backlinks-weekly": {
            "task": "mos.worker.tasks.backlinks_weekly",
            "schedule": crontab(hour=9, minute=0, day_of_week=1),
        },
        "competitors-weekly": {
            "task": "mos.worker.tasks.competitors_weekly",
            "schedule": crontab(hour=9, minute=30, day_of_week=1),
        },
        "opportunities-daily": {
            "task": "mos.worker.tasks.opportunities_daily",
            "schedule": crontab(hour=10, minute=30),
        },
    },
)
app.autodiscover_tasks(["mos.worker"])
