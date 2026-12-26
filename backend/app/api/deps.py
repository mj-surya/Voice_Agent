from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Forbidden, NotFound, Unauthorized
from app.core.security import as_aware, decode_access_token, utcnow
from app.core.tenancy import bind_admin, bind_workspace
from app.models import RefreshSession, SystemSetting, User, Workspace, WorkspaceMember


def get_current_user(request: Request, db: Session = Depends(get_db),
                     authorization: str | None = Header(default=None)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized()
    try:
        payload = decode_access_token(authorization.split(" ", 1)[1])
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Your session has expired. Please sign in again.")
    except jwt.InvalidTokenError:
        raise Unauthorized()
    sess = db.get(RefreshSession, payload.get("sid"))
    if not sess or sess.revoked_at is not None or as_aware(sess.expires_at) < utcnow():
        raise Unauthorized("Your session has ended. Please sign in again.")
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise Unauthorized()
    request.state.user_id = user.id
    request.state.session_id = sess.id
    return user


def require_super_admin(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    if not user.is_super_admin:
        raise Forbidden("This area is restricted to platform administrators.")
    bind_admin(db)
    return user


@dataclass
class WorkspaceContext:
    user: User
    workspace: Workspace
    member: WorkspaceMember
    permissions: frozenset[str]
    db: Session

    @property
    def workspace_id(self) -> str:
        return self.workspace.id

    def can(self, perm: str) -> bool:
        return perm in self.permissions

    def require(self, perm: str) -> None:
        if perm not in self.permissions:
            raise Forbidden()


def get_workspace_context(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_workspace_id: str | None = Header(default=None),
) -> WorkspaceContext:
    if not x_workspace_id:
        raise NotFound("Workspace")
    bind_workspace(db, x_workspace_id)
    if not user.is_super_admin:
        setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "maintenance"))
        if setting and (setting.value or {}).get("enabled"):
            message = (setting.value or {}).get("message") or "The workspace app is temporarily unavailable for maintenance. Please try again shortly."
            raise AppError(message, "maintenance_mode", 503)
    member = db.scalar(select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == x_workspace_id, WorkspaceMember.user_id == user.id,
        WorkspaceMember.status == "active"))
    if not member:
        # Same response whether the workspace doesn't exist or belongs to someone else.
        raise NotFound("Workspace")
    ws = db.get(Workspace, x_workspace_id)
    if ws.status == "suspended":
        raise Forbidden("This workspace is suspended. Please contact support.")
    return WorkspaceContext(user=user, workspace=ws, member=member,
                            permissions=frozenset(p.key for p in member.role.permissions), db=db)


def require_permission(perm: str):
    def dep(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        ctx.require(perm)
        return ctx
    return dep
