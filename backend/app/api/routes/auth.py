from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError, Forbidden, Unauthorized
from app.core.ratelimit import rate_limit
from app.core.security import hash_password, utcnow, verify_password
from app.core.tenancy import bind_admin
from app.models import RefreshSession, User
from app.schemas.auth import (BootstrapAdminIn, ChangePasswordIn, EmailIn, LoginIn, ProfileUpdate, RegisterIn,
                              ResetPasswordIn, TokenIn)
from app.schemas.common import Message, normalize_phone
from app.services import audit
from app.services import auth as svc
from app.services.email import send_email

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "auralink_refresh"
COOKIE_PATH = "/api/v1/auth"


def _set_refresh(resp: Response, raw: str) -> None:
    resp.set_cookie(COOKIE, raw, max_age=settings.refresh_token_days * 86400, httponly=True,
                    secure=settings.is_production, samesite="strict", path=COOKIE_PATH)


def _token_body(access: str) -> dict:
    return {"access_token": access, "token_type": "bearer", "expires_in": settings.access_token_minutes * 60}


def _csrf(x_requested_with: str | None) -> None:
    # Cookie-authenticated endpoints require a custom header that cross-site forms cannot send.
    if x_requested_with != "auralink":
        raise Forbidden("Missing request header.")


@router.post("/register", status_code=201, dependencies=[Depends(rate_limit("register", 10, 3600))])
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    bind_admin(db)
    user, ws, verification_email_sent = svc.register(
        db, body.full_name, body.email, body.password, body.business_name, request)
    access, raw = svc.start_session(db, user, request)
    db.commit()
    _set_refresh(response, raw)
    return {**_token_body(access), "user": svc.user_out(user), "workspace_id": ws.id,
            "verification_email_sent": verification_email_sent}


@router.post("/login", dependencies=[Depends(rate_limit("login", 20, 60))])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = svc.authenticate(db, body.email, body.password, request)
    access, raw = svc.start_session(db, user, request)
    audit.record(db, "user.login", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    _set_refresh(response, raw)
    return {**_token_body(access), "user": svc.user_out(user)}


@router.post("/refresh", dependencies=[Depends(rate_limit("refresh", 60, 60))])
def refresh(request: Request, response: Response, db: Session = Depends(get_db),
            auralink_refresh: str | None = Cookie(default=None),
            x_requested_with: str | None = Header(default=None)):
    _csrf(x_requested_with)
    if not auralink_refresh:
        raise Unauthorized()
    user, access, raw = svc.rotate(db, auralink_refresh, request)
    _set_refresh(response, raw)
    return {**_token_body(access), "user": svc.user_out(user)}


@router.post("/logout", response_model=Message)
def logout(response: Response, db: Session = Depends(get_db), auralink_refresh: str | None = Cookie(default=None),
           x_requested_with: str | None = Header(default=None)):
    _csrf(x_requested_with)
    if auralink_refresh:
        svc.revoke_session(db, raw_refresh=auralink_refresh)
        db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return {"message": "Signed out."}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return svc.user_out(user)


@router.patch("/me")
def update_me(body: ProfileUpdate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
    if body.phone is not None:
        try:
            user.phone = normalize_phone(body.phone)
        except ValueError as e:
            raise AppError(str(e), "validation_error", 422, {"fields": {"phone": str(e)}})
    audit.record(db, "user.profile_updated", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    return svc.user_out(user)


@router.post("/verify-email", response_model=Message)
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    user = svc.consume_token(db, body.token, "verify_email")
    user.email_verified_at = user.email_verified_at or utcnow()
    audit.record(db, "user.email_verified", actor_id=user.id, target_type="user", target_id=user.id)
    db.commit()
    return {"message": "Your email address is verified."}


@router.post("/resend-verification", response_model=Message, dependencies=[Depends(rate_limit("resend", 5, 3600))])
def resend_verification(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.email_verified_at:
        return {"message": "Your email address is already verified."}
    email_sent = svc.send_verification(db, user)
    db.commit()
    if not email_sent:
        raise AppError("We couldn't send the verification email. Please try again later.",
                       "email_delivery_failed", 503)
    return {"message": "We've sent a new verification link."}


@router.post("/forgot-password", response_model=Message, dependencies=[Depends(rate_limit("forgot", 5, 900))])
def forgot_password(body: EmailIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.is_active:
        raw = svc.issue_email_token(db, user, "reset_password", timedelta(minutes=settings.password_reset_minutes))
        send_email(user.email, "Reset your Auralink password",
                   f"Hi {user.full_name},\n\nReset your password here:\n{settings.public_app_url}/reset-password?token={raw}\n\n"
                   f"This link expires in {settings.password_reset_minutes} minutes. If you didn't ask for this, ignore this email.")
        db.commit()
    # Same response either way: don't reveal which emails have accounts.
    return {"message": "If an account exists for that email, we've sent a reset link."}


@router.post("/reset-password", response_model=Message, dependencies=[Depends(rate_limit("reset", 10, 900))])
def reset_password(body: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    user = svc.consume_token(db, body.token, "reset_password")
    user.password_hash = hash_password(body.password)
    user.failed_logins, user.locked_until = 0, None
    svc.revoke_all(db, user.id)
    audit.record(db, "user.password_reset", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"message": "Your password has been reset. Please sign in."}


@router.post("/change-password", response_model=Message)
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise AppError("Your current password is incorrect.", "validation_error", 422,
                       {"fields": {"current_password": "Incorrect password"}})
    user.password_hash = hash_password(body.new_password)
    current = db.get(RefreshSession, request.state.session_id)
    svc.revoke_all(db, user.id, except_family=current.family_id if current else None)
    audit.record(db, "user.password_changed", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"message": "Password changed. Other devices have been signed out."}


@router.get("/sessions")
def sessions(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current = db.get(RefreshSession, request.state.session_id)
    rows = db.scalars(select(RefreshSession).where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None),
                                                   RefreshSession.expires_at > utcnow())
                      .order_by(RefreshSession.created_at.desc())).all()
    return [{"id": s.id, "created_at": s.created_at, "user_agent": s.user_agent, "ip_address": s.ip_address,
             "current": bool(current and s.family_id == current.family_id)} for s in rows]


@router.delete("/sessions/{session_id}", response_model=Message)
def revoke(session_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(RefreshSession, session_id)
    if not s or s.user_id != user.id:
        raise AppError("Session not found.", "not_found", 404)
    svc.revoke_session(db, session_id=s.id)
    audit.record(db, "session.revoked", actor_id=user.id, target_type="session", target_id=s.id, request=request)
    db.commit()
    return {"message": "Session signed out."}


@router.post("/delete-request", response_model=Message)
def request_deletion(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.deletion_requested_at = user.deletion_requested_at or utcnow()
    audit.record(db, "user.deletion_requested", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"message": "Deletion requested. Our team will process it and confirm by email."}


@router.delete("/delete-request", response_model=Message)
def cancel_deletion(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.deletion_requested_at = None
    audit.record(db, "user.deletion_cancelled", actor_id=user.id, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"message": "Deletion request cancelled."}


@router.get("/bootstrap-status")
def bootstrap_status(db: Session = Depends(get_db)):
    has_admin = bool(db.scalar(select(func.count()).select_from(User).where(User.is_super_admin.is_(True))))
    return {"admin_exists": has_admin, "bootstrap_enabled": bool(settings.admin_bootstrap_token) and not has_admin}


@router.post("/bootstrap-admin", status_code=201, dependencies=[Depends(rate_limit("bootstrap", 5, 3600))])
def bootstrap_admin(body: BootstrapAdminIn, request: Request, db: Session = Depends(get_db)):
    """First-run only: creates the platform super admin. Requires ADMIN_BOOTSTRAP_TOKEN and no existing admin."""
    import hmac
    if not settings.admin_bootstrap_token or not hmac.compare_digest(body.token, settings.admin_bootstrap_token):
        raise Forbidden("Invalid setup token.")
    if db.scalar(select(User.id).where(User.is_super_admin.is_(True)).limit(1)):
        raise Forbidden("A platform administrator already exists.")
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise AppError("That email is already registered.", "conflict", 409)
    admin = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password),
                 is_super_admin=True, email_verified_at=utcnow())
    db.add(admin)
    db.flush()
    audit.record(db, "admin.bootstrapped", actor_id=admin.id, target_type="user", target_id=admin.id, request=request)
    db.commit()
    return {"message": "Administrator created. You can now sign in."}
