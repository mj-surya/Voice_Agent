from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_current_user, get_workspace_context, require_permission
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.security import as_aware, hash_token, new_opaque_token, utcnow
from app.core.tenancy import bind_admin, bind_workspace
from app.models import Role, User, Workspace, WorkspaceInvitation, WorkspaceMember
from app.schemas.workspace import INDUSTRIES, InviteIn, OnboardingUpdate, RoleChange, WorkspaceCreate, WorkspaceProfile
from app.services import audit, entitlements
from app.services.auth import create_workspace
from app.services.email import send_email

router = APIRouter(tags=["workspaces"])

ONBOARDING_STEPS = ["profile", "plan", "connect", "agent", "configure", "knowledge", "test", "activate"]


def ws_out(ws: Workspace, member: WorkspaceMember | None = None) -> dict:
    out = {k: getattr(ws, k) for k in ("id", "name", "slug", "industry", "business_email", "contact_number", "country",
                                        "timezone", "website", "description", "status", "is_demo", "created_at")}
    out["onboarding"] = {"steps": ONBOARDING_STEPS, "completed_steps": (ws.onboarding or {}).get("completed_steps", []),
                         "dismissed": (ws.onboarding or {}).get("dismissed", False),
                         "completed_at": ws.onboarding_completed_at}
    if member:
        out["role"] = {"key": member.role.key, "name": member.role.name}
        out["permissions"] = sorted(p.key for p in member.role.permissions)
    return out


@router.get("/meta/industries")
def industries():
    return INDUSTRIES


@router.get("/workspaces")
def my_workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bind_admin(db)
    members = db.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id,
                                                       WorkspaceMember.status == "active")).all()
    return [ws_out(db.get(Workspace, m.workspace_id), m) for m in members]


@router.post("/workspaces", status_code=201)
def new_workspace(body: WorkspaceCreate, request: Request, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    bind_admin(db)
    data = body.model_dump(exclude_none=True, mode="json")
    ws = create_workspace(db, user, data.pop("name"), **data)
    audit.record(db, "workspace.created", actor_id=user.id, workspace_id=ws.id, target_type="workspace",
                 target_id=ws.id, request=request)
    db.commit()
    m = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.user_id == user.id))
    return ws_out(ws, m)


@router.get("/workspace")
def current(ctx: WorkspaceContext = Depends(get_workspace_context)):
    out = ws_out(ctx.workspace, ctx.member)
    out["limits"] = entitlements.limits(ctx.db, ctx.workspace)
    out["usage"] = entitlements.usage(ctx.db, ctx.workspace)
    return out


@router.patch("/workspace")
def update_profile(body: WorkspaceProfile, request: Request,
                   ctx: WorkspaceContext = Depends(require_permission("workspace.manage"))):
    changes = body.model_dump(exclude_unset=True, mode="json")
    for k, v in changes.items():
        if k == "name" and not v:
            continue
        setattr(ctx.workspace, k, v)
    audit.record(ctx.db, "workspace.updated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="workspace", target_id=ctx.workspace_id, details={"fields": sorted(changes)}, request=request)
    ctx.db.commit()
    return ws_out(ctx.workspace, ctx.member)


@router.patch("/workspace/onboarding")
def update_onboarding(body: OnboardingUpdate, ctx: WorkspaceContext = Depends(require_permission("workspace.manage"))):
    state = dict(ctx.workspace.onboarding or {})
    done = list(state.get("completed_steps", []))
    if body.complete_step:
        if body.complete_step not in ONBOARDING_STEPS:
            raise AppError("Unknown setup step.", "validation_error", 422)
        if body.complete_step not in done:
            done.append(body.complete_step)
    if body.dismissed is not None:
        state["dismissed"] = body.dismissed
    state["completed_steps"] = done
    ctx.workspace.onboarding = state
    if set(ONBOARDING_STEPS) <= set(done) and not ctx.workspace.onboarding_completed_at:
        ctx.workspace.onboarding_completed_at = utcnow()
    ctx.db.commit()
    return ws_out(ctx.workspace, ctx.member)["onboarding"]


# ---- Roles & team ------------------------------------------------------------------------------

@router.get("/roles")
def roles(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [{"key": r.key, "name": r.name, "description": r.description, "rank": r.rank,
             "permissions": sorted(p.key for p in r.permissions)}
            for r in db.scalars(select(Role).order_by(Role.rank.desc()))]


def _role(db: Session, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if not role:
        raise AppError("Choose a valid role.", "validation_error", 422, {"fields": {"role": "Invalid role"}})
    return role


def _guard_rank(ctx: WorkspaceContext, role: Role) -> None:
    if role.key == "owner":
        raise Forbidden("Ownership can't be assigned here. Contact support to transfer ownership.")
    if role.rank > ctx.member.role.rank:
        raise Forbidden("You can't grant a role higher than your own.")


@router.get("/workspace/members")
def members(ctx: WorkspaceContext = Depends(require_permission("members.view"))):
    rows = ctx.db.scalars(select(WorkspaceMember).where(WorkspaceMember.status == "active")
                          .order_by(WorkspaceMember.created_at)).all()
    invites = ctx.db.scalars(select(WorkspaceInvitation).where(WorkspaceInvitation.accepted_at.is_(None),
                                                               WorkspaceInvitation.revoked_at.is_(None))).all()
    return {
        "members": [{"id": m.id, "user_id": m.user_id, "full_name": m.user.full_name, "email": m.user.email,
                     "role": m.role.key, "role_name": m.role.name, "joined_at": m.created_at,
                     "is_you": m.user_id == ctx.user.id} for m in rows],
        "invitations": [{"id": i.id, "email": i.email, "role": i.role.key, "role_name": i.role.name,
                         "created_at": i.created_at, "expires_at": i.expires_at,
                         "expired": as_aware(i.expires_at) < utcnow()} for i in invites],
    }


@router.post("/workspace/invitations", status_code=201)
def invite(body: InviteIn, request: Request, ctx: WorkspaceContext = Depends(require_permission("members.manage"))):
    role = _role(ctx.db, body.role)
    _guard_rank(ctx, role)
    email = body.email.lower()
    existing_user = ctx.db.scalar(select(User).where(User.email == email))
    if existing_user and ctx.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.user_id == existing_user.id,
                                                                        WorkspaceMember.status == "active")):
        raise Conflict("That person is already a member of this workspace.")
    if ctx.db.scalar(select(WorkspaceInvitation.id).where(WorkspaceInvitation.email == email,
                                                          WorkspaceInvitation.accepted_at.is_(None),
                                                          WorkspaceInvitation.revoked_at.is_(None),
                                                          WorkspaceInvitation.expires_at > utcnow())):
        raise Conflict("An invitation is already pending for that email.")
    entitlements.ensure_capacity(ctx.db, ctx.workspace, "users")
    raw, hashed = new_opaque_token()
    inv = WorkspaceInvitation(email=email, role_id=role.id, token_hash=hashed, invited_by_id=ctx.user.id,
                              expires_at=utcnow() + timedelta(days=7))
    ctx.db.add(inv)
    ctx.db.flush()
    send_email(email, f"You're invited to {ctx.workspace.name} on Auralink",
               f"{ctx.user.full_name} invited you to join {ctx.workspace.name} as {role.name}.\n\n"
               f"Accept the invitation: {settings.public_app_url}/accept-invite?token={raw}\n\nThis link expires in 7 days.")
    audit.record(ctx.db, "member.invited", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="invitation", target_id=inv.id, details={"email": email, "role": role.key}, request=request)
    ctx.db.commit()
    return {"id": inv.id, "email": email, "role": role.key, "expires_at": inv.expires_at}


@router.delete("/workspace/invitations/{invitation_id}")
def revoke_invite(invitation_id: str, request: Request,
                  ctx: WorkspaceContext = Depends(require_permission("members.manage"))):
    inv = ctx.db.get(WorkspaceInvitation, invitation_id)
    if not inv or inv.workspace_id != ctx.workspace_id:
        raise NotFound("Invitation")
    inv.revoked_at = utcnow()
    audit.record(ctx.db, "member.invitation_revoked", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="invitation", target_id=inv.id, request=request)
    ctx.db.commit()
    return {"message": "Invitation revoked."}


@router.post("/invitations/accept")
def accept_invite(body: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bind_admin(db)
    token = str(body.get("token", ""))
    inv = db.scalar(select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == hash_token(token)))
    if not inv or inv.accepted_at or inv.revoked_at or as_aware(inv.expires_at) < utcnow():
        raise AppError("This invitation is invalid or has expired.", "invalid_token", 400)
    if inv.email != user.email:
        raise Forbidden("This invitation was sent to a different email address.")
    bind_workspace(db, inv.workspace_id)
    existing = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == inv.workspace_id,
                                                       WorkspaceMember.user_id == user.id))
    if existing:
        existing.status, existing.role_id = "active", inv.role_id
    else:
        db.add(WorkspaceMember(workspace_id=inv.workspace_id, user_id=user.id, role_id=inv.role_id))
    inv.accepted_at = utcnow()
    audit.record(db, "member.joined", actor_id=user.id, workspace_id=inv.workspace_id, target_type="user",
                 target_id=user.id, request=request)
    db.commit()
    return {"workspace_id": inv.workspace_id}


def _member(ctx: WorkspaceContext, member_id: str) -> WorkspaceMember:
    m = ctx.db.get(WorkspaceMember, member_id)
    if not m or m.workspace_id != ctx.workspace_id or m.status != "active":
        raise NotFound("Member")
    return m


@router.patch("/workspace/members/{member_id}")
def change_role(member_id: str, body: RoleChange, request: Request,
                ctx: WorkspaceContext = Depends(require_permission("members.manage"))):
    m = _member(ctx, member_id)
    role = _role(ctx.db, body.role)
    if m.role.key == "owner":
        raise Forbidden("The workspace owner's role can't be changed.")
    if m.user_id == ctx.user.id:
        raise Forbidden("You can't change your own role.")
    if m.role.rank > ctx.member.role.rank:
        raise Forbidden("You can't change the role of someone more senior than you.")
    _guard_rank(ctx, role)
    old = m.role.key
    m.role_id = role.id
    audit.record(ctx.db, "member.role_changed", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="member", target_id=m.id, details={"from": old, "to": role.key}, request=request)
    ctx.db.commit()
    return {"message": "Role updated."}


@router.delete("/workspace/members/{member_id}")
def remove_member(member_id: str, request: Request,
                  ctx: WorkspaceContext = Depends(require_permission("members.manage"))):
    m = _member(ctx, member_id)
    if m.role.key == "owner":
        raise Forbidden("The workspace owner can't be removed.")
    if m.role.rank > ctx.member.role.rank:
        raise Forbidden("You can't remove someone more senior than you.")
    m.status = "removed"
    audit.record(ctx.db, "member.removed", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="member", target_id=m.id, details={"user_id": m.user_id}, request=request)
    ctx.db.commit()
    return {"message": "Member removed. Their access has been revoked."}
