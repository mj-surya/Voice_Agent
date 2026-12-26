from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: Session = Depends(get_db)):
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    if settings.redis_url:
        try:
            import redis
            redis.Redis.from_url(settings.redis_url, socket_timeout=2).ping()
            checks["queue"] = "ok"
        except Exception:
            checks["queue"] = "error"
    else:
        checks["queue"] = "inline"
    ok = all(v in ("ok", "inline") for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)


@router.get("/meta/app")
def app_meta():
    return {"name": settings.app_name, "demo_mode": settings.demo_mode, "environment": settings.app_env}
