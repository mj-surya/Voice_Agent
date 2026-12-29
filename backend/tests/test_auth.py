from conftest import PASSWORD, last_link_token, login, register
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import AuditLog

H = {"X-Requested-With": "auralink"}


def test_register_creates_user_workspace_and_owner_role(client):
    a = register(client)
    me = a.get("/api/v1/auth/me", ws=None).json()
    assert me["email"] == "owner@example.com" and me["email_verified"] is False
    ws = a.get("/api/v1/workspace").json()
    assert ws["name"] == "Acme Corp" and ws["role"]["key"] == "owner"
    assert "members.manage" in ws["permissions"]


def test_register_succeeds_when_verification_email_is_unavailable(client, monkeypatch):
    def fail_email(*_args, **_kwargs):
        raise OSError("Network is unreachable")

    monkeypatch.setattr("app.services.auth.send_email", fail_email)
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Asha Owner", "email": "owner@example.com", "password": PASSWORD,
        "business_name": "Acme Corp",
    })
    assert r.status_code == 201
    assert r.json()["verification_email_sent"] is False
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200


def test_register_validation_and_duplicates(client):
    r = client.post("/api/v1/auth/register", json={"full_name": "A", "email": "bad", "password": "short", "business_name": "X"})
    assert r.status_code == 422
    fields = r.json()["error"]["details"]["fields"]
    assert {"full_name", "email", "password", "business_name"} <= set(fields)
    register(client)
    r = client.post("/api/v1/auth/register", json={"full_name": "Asha", "email": "OWNER@example.com", "password": PASSWORD,
                                                   "business_name": "Other"})
    assert r.status_code == 409


def test_login_wrong_password_generic_error_and_lockout(client):
    register(client)
    r = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong-password1"})
    assert r.status_code == 401 and r.json()["error"]["message"] == "Incorrect email or password."
    r = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password1"})
    assert r.status_code == 401 and r.json()["error"]["message"] == "Incorrect email or password."
    for _ in range(8):
        client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong-password1"})
    r = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 423


def test_login_records_account_event_without_workspace_scope(client):
    register(client)
    r = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 200
    with SessionLocal() as db:
        event = db.scalar(select(AuditLog).where(AuditLog.action == "user.login"))
    assert event is not None and event.workspace_id is None


def test_protected_routes_require_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client):
    register(client)
    old = client.cookies.get("auralink_refresh")
    assert old
    assert client.post("/api/v1/auth/refresh").status_code == 403  # CSRF header required
    r = client.post("/api/v1/auth/refresh", headers=H)
    assert r.status_code == 200
    new = client.cookies.get("auralink_refresh")
    assert new and new != old
    # Replaying the old token revokes the whole family
    client.cookies.clear()  # remove the rotated token so the replay request sends exactly one cookie
    client.cookies.set("auralink_refresh", old, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh", headers=H).status_code == 401
    client.cookies.clear()
    client.cookies.set("auralink_refresh", new, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh", headers=H).status_code == 401
    # Access tokens tied to the revoked session stop working too
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 401


def test_logout_revokes_session(client):
    a = register(client)
    assert client.post("/api/v1/auth/logout", headers=H).status_code == 200
    assert a.get("/api/v1/auth/me", ws=None).status_code == 401


def test_email_verification(client):
    a = register(client)
    token = last_link_token("verify-email")
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert a.get("/api/v1/auth/me", ws=None).json()["email_verified"] is True
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400  # single use


def test_forgot_and_reset_password(client):
    register(client)
    r = client.post("/api/v1/auth/forgot-password", json={"email": "owner@example.com"})
    r2 = client.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.com"})
    assert r.json() == r2.json()  # no account enumeration
    token = last_link_token("reset-password")
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "weak"}).status_code == 422
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "NewPassw0rd99"}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD}).status_code == 401
    login(client, "owner@example.com", "NewPassw0rd99")


def test_change_password_and_sessions(client):
    a = register(client)
    r = a.post("/api/v1/auth/change-password", ws=None, json={"current_password": "nope", "new_password": "NewPassw0rd99"})
    assert r.status_code == 422
    other = login(client, "owner@example.com")
    sessions = a.get("/api/v1/auth/sessions", ws=None).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    r = a.post("/api/v1/auth/change-password", ws=None, json={"current_password": PASSWORD, "new_password": "NewPassw0rd99"})
    assert r.status_code == 200
    assert other.get("/api/v1/auth/me", ws=None).status_code == 401  # other device signed out
    assert a.get("/api/v1/auth/me", ws=None).status_code == 200


def test_profile_update_and_deletion_request(client):
    a = register(client)
    r = a.patch("/api/v1/auth/me", ws=None, json={"full_name": "Asha K", "phone": "98765 43210"})
    assert r.status_code == 200 and r.json()["phone"] == "+919876543210"
    assert a.patch("/api/v1/auth/me", ws=None, json={"phone": "12"}).status_code == 422
    assert a.post("/api/v1/auth/delete-request", ws=None).status_code == 200
    assert a.get("/api/v1/auth/me", ws=None).json()["deletion_requested_at"]


def test_bootstrap_admin_once(client):
    assert client.get("/api/v1/auth/bootstrap-status").json()["bootstrap_enabled"] is True
    body = {"token": "wrong", "full_name": "Root", "email": "root@example.com", "password": PASSWORD}
    assert client.post("/api/v1/auth/bootstrap-admin", json=body).status_code == 403
    body["token"] = "boot-token-xyz"
    assert client.post("/api/v1/auth/bootstrap-admin", json=body).status_code == 201
    assert client.post("/api/v1/auth/bootstrap-admin", json={**body, "email": "x@example.com"}).status_code == 403
    assert login(client, "root@example.com").get("/api/v1/admin/overview", ws=None).status_code == 200
