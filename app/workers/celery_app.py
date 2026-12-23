from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

celery_app = Celery("nhi", broker=get_settings().redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=900,
    task_ignore_result=True,  # outcomes live in research_jobs
    timezone="Africa/Lagos",
    broker_transport_options={
        "priority_steps": list(range(10)),
        "queue_order_strategy": "priority",
    },
    beat_schedule={
        "daily-event-discovery": {
            "task": "nhi.schedule",
            "schedule": crontab(hour=3, minute=17),
            "args": ("discover_events", {"max_queries": 20, "follow": True}),
        },
        "weekly-github-discovery": {
            "task": "nhi.schedule",
            "schedule": crontab(day_of_week="monday", hour=4, minute=23),
            "args": ("search_github", {}),
        },
    },
)
