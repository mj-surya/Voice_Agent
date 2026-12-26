from fastapi import Request
from sqlalchemy.orm import Session

from app.core.logging import correlation_id
from app.models import AuditLog


def record(db: Session, action: str, *, actor_id: str | None = None, workspace_id: str | None = None,
           target_type: str | None = None, target_id: str | None = None, details: dict | None = None,
           request: Request | None = None) -> AuditLog:
    entry = AuditLog(
        action=action, actor_user_id=actor_id, workspace_id=workspace_id, target_type=target_type,
        target_id=target_id, details=details or {}, correlation_id=correlation_id.get(),
        ip_address=(request.client.host if request and request.client else None),
        user_agent=(request.headers.get("user-agent", "")[:300] if request else None),
    )
    db.add(entry)
    return entry
