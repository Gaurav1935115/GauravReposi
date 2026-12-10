from datetime import UTC, datetime

from mos.worker.celery_app import app


@app.task(name="mos.worker.tasks.heartbeat")
def heartbeat() -> str:
    """Lets monitoring confirm beat + workers are alive."""
    return datetime.now(UTC).isoformat()
