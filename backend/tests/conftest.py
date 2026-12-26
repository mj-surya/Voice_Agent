import os
import tempfile
from cryptography.fernet import Fernet

_tmp = tempfile.mkdtemp(prefix="auralink-test-")
os.environ.update({
    "APP_ENV": "test", "DATABASE_URL": f"sqlite:///{_tmp}/test.db", "REDIS_URL": "", "EMAIL_BACKEND": "console",
    "SECRET_KEY": "test-secret-key-0123456789-abcdefghijklmnop", "ELEVENLABS_API_KEY": "", "DEMO_MODE": "true",
    "TELEPHONY_WEBHOOK_TOKEN": "cbtoken123", "ELEVENLABS_WEBHOOK_SECRET": "whsec_test", "RAZORPAY_WEBHOOK_SECRET": "rzp_wh",
    "ADMIN_BOOTSTRAP_TOKEN": "boot-token-xyz",
    "ENCRYPTION_KEY": Fernet.generate_key().decode(),
})

import re  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import ratelimit  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.integrations.base import HttpClient  # noqa: E402
from app.main import app  # noqa: E402
from app.services import email  # noqa: E402
from app.services.seed import seed_reference_data  # noqa: E402

PASSWORD = "Str0ngPassw0rd!"


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "exotel_account_sid", "acme1")
    monkeypatch.setattr(settings, "exotel_api_key", "key_1234567890")
    monkeypatch.setattr(settings, "exotel_api_token", "tok_supersecret_9876")
    monkeypatch.setattr(settings, "exotel_region", "in")
    monkeypatch.setattr(settings, "exotel_voice_app_id", "12345")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_reference_data(db)
    ratelimit.reset_all()
    email.outbox.clear()
    HttpClient.transport = None
    yield
    HttpClient.transport = None


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


class Actor:
    def __init__(self, client: TestClient, token: str, workspace_id: str | None, email_: str):
        self.client, self.token, self.workspace_id, self.email = client, token, workspace_id, email_

    def h(self, ws: str | None = "default") -> dict:
        h = {"Authorization": f"Bearer {self.token}"}
        wid = self.workspace_id if ws == "default" else ws
        if wid:
            h["X-Workspace-Id"] = wid
        return h

    def get(self, url, **kw):
        return self.client.get(url, headers=self.h(kw.pop("ws", "default")), **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.h(kw.pop("ws", "default")), **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.h(kw.pop("ws", "default")), **kw)

    def put(self, url, **kw):
        return self.client.put(url, headers=self.h(kw.pop("ws", "default")), **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self.h(kw.pop("ws", "default")), **kw)


def register(client: TestClient, email_: str = "owner@example.com", business: str = "Acme Corp") -> Actor:
    r = client.post("/api/v1/auth/register", json={"full_name": "Asha Owner", "email": email_, "password": PASSWORD,
                                                   "business_name": business})
    assert r.status_code == 201, r.text
    d = r.json()
    return Actor(client, d["access_token"], d["workspace_id"], email_)


def login(client: TestClient, email_: str, password: str = PASSWORD) -> Actor:
    r = client.post("/api/v1/auth/login", json={"email": email_, "password": password})
    assert r.status_code == 200, r.text
    return Actor(client, r.json()["access_token"], None, email_)


def make_admin(client: TestClient, email_: str = "admin@example.com") -> Actor:
    from app.cli import create_admin
    create_admin(email_, "Platform Admin", PASSWORD)
    return login(client, email_)


def last_link_token(kind: str) -> str:
    for m in reversed(email.outbox):
        if kind in m["text"]:
            return re.search(r"token=([\w\-]+)", m["text"]).group(1)
    raise AssertionError(f"no {kind} email")


def mock_http(handler):
    HttpClient.transport = httpx.MockTransport(handler)
