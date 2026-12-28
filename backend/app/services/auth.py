import logging
import re
import uuid
from datetime import timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, Conflict, Unauthorized
from app.core.security import (as_aware, create_access_token, hash_password, hash_token, needs_rehash,
                               new_opaque_token, utcnow, verify_password)
from app.models import RefreshSession, Role, User, UserToken, Workspace, WorkspaceMember
from app.services import audit
from app.services.email import send_email

MAX_FAILED = 8
LOCK_MINUTES = 15
log = logging.getLogger("auralink.auth")


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "phone": u.phone,
            "is_super_admin": u.is_super_admin, "email_verified": u.email_verified_at is not None,
            "created_at": u.created_at, "deletion_requested_at": u.deletion_requested_at}


def slugify(name: str, db: Session) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "workspace"
    slug, n = base, 1
    while db.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


def create_workspace(db: Session, owner: User, name: str, **profile) -> Workspace:
    ws = Workspace(name=name, slug=slugify(name, db), owner_id=owner.id,
                   business_email=profile.pop("business_email", owner.email), onboarding={"completed_steps": []},
                   **profile)
    db.add(ws)
    db.flush()
    owner_role = db.scalar(select(Role).where(Role.key == "owner"))
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=owner.id, role_id=owner_role.id))
    return ws


def issue_email_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    raw, hashed = new_opaque_token()
    db.add(UserToken(user_id=user.id, purpose=purpose, token_hash=hashed, expires_at=utcnow() + ttl))
    return raw


def send_verification(db: Session, user: User) -> bool:
    raw = issue_email_token(db, user, "verify_email", timedelta(hours=settings.email_token_hours))
    link = f"{settings.public_app_url}/verify-email?token={raw}"
    try:
        send_email(user.email, "Verify your Auralink email",
                   f"Hi {user.full_name},\n\nConfirm your email address to finish setting up Auralink:\n{link}\n\n"
                   f"This link expires in {settings.email_token_hours} hours.")
    except Exception as exc:
        # Mail is an optional side effect. In particular, free Render services block SMTP,
        # so an unavailable mail server must not roll back a new account.
        log.warning("Verification email delivery failed: %s", exc)
        return False
    return True


def register(db: Session, full_name: str, email: str, password: str, business_name: str,
             request: Request | None = None) -> tuple[User, Workspace, bool]:
    email = email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("An account with this email already exists. Try signing in instead.")
    user = User(email=email, full_name=full_name, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    ws = create_workspace(db, user, business_name)
    email_sent = send_verification(db, user)
    audit.record(db, "user.registered", actor_id=user.id, workspace_id=ws.id, target_type="user",
                 target_id=user.id, request=request)
    db.commit()
    return user, ws, email_sent


def authenticate(db: Session, email: str, password: str, request: Request | None = None) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    generic = Unauthorized("Incorrect email or password.")
    if not user:
        verify_password(password, "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$invalidinvalidinvalidinvalid")  # timing
        raise generic
    if user.locked_until and as_aware(user.locked_until) > utcnow():
        raise AppError("Too many failed attempts. Please try again in a few minutes or reset your password.",
                       "account_locked", 423)
    if not verify_password(password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until = utcnow() + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        audit.record(db, "user.login_failed", actor_id=user.id, target_type="user", target_id=user.id, request=request)
        db.commit()
        raise generic
    if not user.is_active:
        raise AppError("This account has been deactivated. Please contact support.", "account_inactive", 403)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, utcnow()
    return user


def start_session(db: Session, user: User, request: Request | None = None,
                  family_id: str | None = None) -> tuple[str, str]:
    """Create a refresh session. Returns (access_token, raw_refresh_token)."""
    raw, hashed = new_opaque_token()
    sess = RefreshSession(
        user_id=user.id, family_id=family_id or uuid.uuid4().hex, token_hash=hashed,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
        user_agent=(request.headers.get("user-agent", "")[:300] if request else None),
        ip_address=(request.client.host if request and request.client else None),
    )
    db.add(sess)
    db.flush()
    return create_access_token(user.id, sess.id, user.is_super_admin), raw


def rotate(db: Session, raw_refresh: str, request: Request | None = None) -> tuple[User, str, str]:
    sess = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(raw_refresh)))
    if not sess:
        raise Unauthorized("Your session has ended. Please sign in again.")
    if sess.rotated_at is not None or sess.revoked_at is not None:
        # Reuse of a rotated/revoked token => likely theft. Revoke the whole family.
        db.execute(update(RefreshSession).where(RefreshSession.family_id == sess.family_id,
                                                RefreshSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
        audit.record(db, "session.refresh_reuse_detected", actor_id=sess.user_id, target_type="session",
                     target_id=sess.id, request=request)
        db.commit()
        raise Unauthorized("Your session has ended. Please sign in again.")
    if as_aware(sess.expires_at) < utcnow():
        raise Unauthorized("Your session has expired. Please sign in again.")
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise Unauthorized()
    sess.rotated_at = utcnow()
    sess.revoked_at = utcnow()
    access, new_raw = start_session(db, user, request, family_id=sess.family_id)
    db.commit()
    return user, access, new_raw


def revoke_session(db: Session, raw_refresh: str | None = None, session_id: str | None = None) -> None:
    q = select(RefreshSession)
    q = q.where(RefreshSession.token_hash == hash_token(raw_refresh)) if raw_refresh else q.where(RefreshSession.id == session_id)
    sess = db.scalar(q)
    if sess:
        db.execute(update(RefreshSession).where(RefreshSession.family_id == sess.family_id,
                                                RefreshSession.revoked_at.is_(None)).values(revoked_at=utcnow()))


def revoke_all(db: Session, user_id: str, except_family: str | None = None) -> None:
    q = update(RefreshSession).where(RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None))
    if except_family:
        q = q.where(RefreshSession.family_id != except_family)
    db.execute(q.values(revoked_at=utcnow()))


def consume_token(db: Session, raw: str, purpose: str) -> User:
    tok = db.scalar(select(UserToken).where(UserToken.token_hash == hash_token(raw), UserToken.purpose == purpose))
    if not tok or tok.used_at is not None or as_aware(tok.expires_at) < utcnow():
        raise AppError("This link is invalid or has expired. Please request a new one.", "invalid_token", 400)
    tok.used_at = utcnow()
    return db.get(User, tok.user_id)
