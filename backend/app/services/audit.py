from fastapi import Request
from sqlalchemy import text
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

    if workspace_id is None and actor_id is not None and db.get_bind().dialect.name == "postgresql":
        # Account-level audit records have no workspace. Temporarily use the existing
        # platform RLS scope for only this INSERT, then restore the caller's scope.
        # This works with databases that have already applied the original RLS migration.
        previous_scope = db.execute(
            text("SELECT current_setting('auralink.workspace_id', true)")
        ).scalar_one_or_none()
        db.execute(text("SELECT set_config('auralink.workspace_id', '*', true)"))
        db.add(entry)
        db.flush([entry])
        db.execute(
            text("SELECT set_config('auralink.workspace_id', :scope, true)"),
            {"scope": previous_scope or ""},
        )
        return entry

    db.add(entry)
    return entry
