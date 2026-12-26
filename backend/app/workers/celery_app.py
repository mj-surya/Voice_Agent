from celery import Celery

from app.core.config import settings

celery = Celery("auralink", broker=settings.redis_url or "memory://", backend=None, include=["app.workers.tasks"])
celery.conf.update(
    task_serializer="json", accept_content=["json"], timezone="UTC", enable_utc=True,
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    # Without Redis (local dev / tests) tasks run inline so the app works with a single process.
    task_always_eager=not bool(settings.redis_url), task_eager_propagates=False,
    beat_schedule={
        "recheck-phone-systems": {"task": "app.workers.tasks.recheck_phone_systems", "schedule": 6 * 3600},
        "retry-failed-webhooks": {"task": "app.workers.tasks.retry_failed_webhooks", "schedule": 300},
        "sync-conversations": {"task": "app.workers.tasks.sync_conversations", "schedule": 600},
        "campaign-tick": {"task": "app.workers.tasks.campaign_tick", "schedule": 30},
        "send-periodic-reports": {"task": "app.workers.tasks.send_periodic_reports", "schedule": 60},
        "sync-provider-costs": {"task": "app.workers.tasks.sync_provider_costs", "schedule": 1800},
        "billing-cycle": {"task": "app.workers.tasks.billing_cycle_tick", "schedule": 3600},
        "billing-dunning": {"task": "app.workers.tasks.dunning_tick", "schedule": 3600},
    },
)
