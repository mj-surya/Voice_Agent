import hashlib
import hmac
import json
import time

import httpx

from app.core.db import SessionLocal
from app.integrations.base import HttpClient, ProviderError, classify
from app.integrations.errors import to_app_error
from app.integrations.payments import verify_webhook_signature
from app.integrations.voice_ai.webhooks import verify_signature
from app.models import Agent, CallRecord, Conversation, ConversationTranscript, IntegrationCredential, WebhookEvent
from conftest import make_admin, mock_http, register

BAL = {"Account": {"AccountSid": "acme1", "BalanceData": {"Balance": "523.10", "Currency": "INR", "PricingPlan": "x"}}}
NUMS = {"page": 0, "page_size": 100, "incoming_phone_numbers": [
    {"sid": "PN1", "phone_number": "+918047112233", "friendly_name": "Main", "capabilities": {"voice": True}, "country": "IN"}]}


def telephony_ok(request: httpx.Request) -> httpx.Response:
    assert request.headers["authorization"].startswith("Basic ")
    if request.url.host != "api.in.exotel.com":
        return httpx.Response(401, text="Authentication failed")
    if request.url.path == "/v1/Accounts/acme1/Balance.json":
        return httpx.Response(200, json=BAL)
    if request.url.path == "/v2_beta/Accounts/acme1/IncomingPhoneNumbers":
        return httpx.Response(200, json=NUMS)
    return httpx.Response(404, text="nope")


def test_phone_system_is_platform_managed_and_hides_credentials(client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "exotel_region", "sg")
    monkeypatch.setattr(settings, "voice_ai_api_key", "platform-test-key")
    a = register(client)
    mock_http(telephony_ok)
    r = a.get("/api/v1/connections/phone-system")
    assert r.status_code == 200, r.text
    assert r.json()["platform_configured"] is True
    acct = r.json()["account"]
    assert acct["status"] == "verified" and acct["region"] == "India" and acct["number_count"] is None
    assert acct["managed_by_platform"] is True
    statuses = {c["key"]: c["status"] for c in acct["checks"]}
    assert statuses["credentials"] == "pass" and statuses["voicebot"] == "pass"
    body = json.dumps(r.json())
    assert "tok_supersecret" not in body and "key_1234567890" not in body
    assert a.post("/api/v1/connections/phone-system", json={}).status_code == 405
    assert a.delete("/api/v1/connections/phone-system").status_code == 405
    with SessionLocal() as db:
        assert db.query(IntegrationCredential).count() == 0


def test_bad_platform_credentials_are_friendly_and_not_stored(client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "exotel_api_key", "bad_key")
    a = register(client)
    mock_http(lambda req: httpx.Response(401, text='{"RestException":{"Message":"Authentication is required to view"}}'))
    r = a.get("/api/v1/connections/phone-system")
    assert r.status_code == 200 and r.json()["account"]["status"] == "failed"
    assert "RestException" not in r.text and "exotel" not in r.text.lower()
    with SessionLocal() as db:
        assert db.query(IntegrationCredential).count() == 0


def test_viewer_cannot_recheck_phone_service(client):
    from tests.test_rbac import _invite_and_join
    owner = register(client)
    owner.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    v = _invite_and_join(client, owner, "v@example.com", "viewer")
    assert v.post("/api/v1/connections/phone-system/recheck").status_code == 403


def test_error_classification_and_retries():
    assert classify(401, "") == "auth"
    assert classify(429, "max concurrency reached") == "concurrency"
    assert classify(400, "Insufficient balance") == "insufficient_balance"
    assert classify(503, "") == "unavailable"
    calls = {"n": 0}

    def flaky(req):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, json={"ok": True})
    mock_http(flaky)
    c = HttpClient("telephony", "https://api.example.test", max_retries=2)
    import app.integrations.base as base
    base.time.sleep = lambda s: None  # no real backoff in tests
    assert c.json("GET", "/x") == {"ok": True} and calls["n"] == 3
    calls["n"] = 0
    try:
        c.json("POST", "/x")  # POST is not retried
    except ProviderError as e:
        assert e.kind == "unavailable" and calls["n"] == 1
    e = to_app_error(ProviderError("insufficient_balance", "telephony", 403, "raw"))
    assert e.status == 402 and "raw" not in e.message


def test_voice_ai_signature_verification():
    body, secret, ts = b'{"type":"post_call_transcription"}', "whsec_test", int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert verify_signature(body, f"t={ts},v0={sig}", secret)
    assert not verify_signature(body + b" ", f"t={ts},v0={sig}", secret)
    assert not verify_signature(body, f"t={ts - 7200},v0={sig}", secret)  # stale
    assert not verify_signature(body, None, secret)


def test_payment_signature_verification():
    body = b'{"event":"payment.captured"}'
    sig = hmac.new(b"rzp_wh", body, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(body, sig)
    assert not verify_webhook_signature(body, "0" * 64)


def _voice_webhook(client, payload: dict):
    raw = json.dumps(payload).encode()
    ts = int(time.time())
    sig = hmac.new(b"whsec_test", f"{ts}.".encode() + raw, hashlib.sha256).hexdigest()
    return client.post("/api/v1/webhooks/voice-ai", content=raw,
                       headers={"ElevenLabs-Signature": f"t={ts},v0={sig}", "Content-Type": "application/json"})


def test_post_call_webhook_stores_conversation_idempotently(client):
    a = register(client)
    with SessionLocal() as db:
        db.add(Agent(workspace_id=a.workspace_id, name="Support", external_ref="agent_ext_1"))
        db.commit()
    payload = {"type": "post_call_transcription", "event_timestamp": 1766000000, "data": {
        "conversation_id": "conv_1", "agent_id": "agent_ext_1", "status": "done",
        "metadata": {"start_time_unix_secs": 1766000000, "call_duration_secs": 95},
        "transcript": [{"role": "agent", "message": "Hello!", "time_in_call_secs": 0},
                       {"role": "user", "message": "Hi, I need help", "time_in_call_secs": 3}],
        "analysis": {"call_successful": "success", "transcript_summary": "Customer asked for help.",
                     "data_collection_results": {"intent": {"value": "support"}}}}}
    r1 = _voice_webhook(client, payload)
    r2 = _voice_webhook(client, payload)
    assert r1.json() == {"ok": True, "duplicate": False} and r2.json()["duplicate"] is True
    with SessionLocal() as db:
        conv = db.query(Conversation).one()
        assert conv.workspace_id == a.workspace_id and conv.duration_seconds == 95 and conv.outcome == "successful"
        assert db.query(ConversationTranscript).count() == 2
        assert db.query(WebhookEvent).one().status == "processed"
    bad = client.post("/api/v1/webhooks/voice-ai", json=payload, headers={"ElevenLabs-Signature": "t=1,v0=00"})
    assert bad.status_code == 401


def test_telephony_callback_token_and_refetch(client):
    a = register(client)
    mock_http(telephony_ok)
    a.get("/api/v1/connections/phone-system")
    with SessionLocal() as db:
        db.add(CallRecord(workspace_id=a.workspace_id, direction="outbound", from_number="+918047112233",
                          to_number="+919800000000", telephony_ref="CA123", status="ringing"))
        db.commit()

    def handler(req):
        if req.url.path == "/v1/Accounts/acme1/Calls/CA123.json":
            return httpx.Response(200, json={"Call": {"Sid": "CA123", "Status": "completed", "Duration": "61"}})
        return telephony_ok(req)
    mock_http(handler)
    url = f"/api/v1/webhooks/telephony/{a.workspace_id}"
    assert client.post(f"{url}/wrong", json={"CallSid": "CA123"}).status_code == 401
    # Callback claims "failed" but the API (authoritative) says completed
    r = client.post(f"{url}/cbtoken123", json={"CallSid": "CA123", "Status": "failed", "EventType": "terminal"})
    assert r.status_code == 200
    with SessionLocal() as db:
        rec = db.query(CallRecord).one()
        assert rec.status == "completed" and rec.duration_seconds == 61


def test_capabilities_registry_is_honest(client):
    a = register(client)
    caps = a.get("/api/v1/capabilities").json()
    assert caps["auth.accounts"]["status"] == "implemented"
    assert caps["agents.studio"]["status"] == "awaiting_credentials"  # built, voice key not set in tests
    assert caps["campaigns"]["status"] == "awaiting_credentials"
    assert caps["contacts.crm"]["status"] == "implemented"
    assert caps["reports.email"]["status"] == "implemented"
    assert caps["billing.checkout"]["status"] == "awaiting_credentials"
    assert caps["finance.admin"]["status"] == "implemented"
    assert caps["telephony.voicebot"]["status"] == "awaiting_credentials"


def test_admin_integrations_white_labelled(client):
    admin = make_admin(client)
    text = admin.get("/api/v1/admin/integrations", ws=None).text.lower()
    for brand in ("exotel", "elevenlabs", "razorpay"):
        assert brand not in text
