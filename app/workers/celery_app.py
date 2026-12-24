from celery import Celery
from celery.schedules import crontab

from app.core.config import Settings, get_settings


def beat_schedule(settings: Settings) -> dict:
    if not settings.schedule_enabled:
        return {}
    follow = {"follow": True, "max_follow": settings.max_follow}

    def job(days: str, hour: int, minute: int, kind: str, params: dict) -> dict:
        return {
            "task": "nhi.schedule",
            "schedule": crontab(day_of_week=days, hour=hour, minute=minute),
            "args": (kind, params),
        }

    refresh = {"stale_days": settings.stale_after_days, "max_sources": settings.max_refresh}
    return {
        "event-discovery": job(
            settings.discovery_days, 3, 17, "discover_events", {"max_queries": 20, **follow}
        ),
        "linkedin-search": job(settings.discovery_days, 3, 47, "search_linkedin", follow),
        "remove-deleted": job("*", 1, 33, "remove_deleted", {}),
        "x-search": job(settings.x_days, 5, 11, "search_x", {}),
        "github-discovery": job(settings.github_days, 4, 23, "search_github", follow),
        "source-refresh": job(settings.refresh_days, 2, 41, "refresh_sources", refresh),
    }


celery_app = Celery("nhi", broker=get_settings().redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=900,
    task_ignore_result=True,  # outcomes live in research_jobs
    timezone="Africa/Lagos",
    task_annotations={"nhi.run_job": {"rate_limit": f"{get_settings().jobs_per_minute}/m"}},
    broker_transport_options={
        "priority_steps": list(range(10)),
        "queue_order_strategy": "priority",
    },
    beat_schedule=beat_schedule(get_settings()),
)
