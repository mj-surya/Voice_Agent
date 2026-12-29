"""Phase 3: phone numbers, routing, test calls, call ingestion and conversations — providers mocked."""
import json
from datetime import timedelta

import httpx
import pytest

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import utcnow
from app.models import CallRecord, Conversation, PhoneNumber, TelephonyAccount
from conftest import mock_http, register
from test_integrations import _voice_webhook

BRANDS = ("elevenlabs", "exotel", "razorpay", "pn_ext", "agt_", "callsid")


class Fake:
    def __init__(self):
        self.calls: list[tuple[str, str, bytes]] = []
        self.catalogue = [
            {"sid": "AV1", "phone_number": "+918047112233", "friendly_name": "Main line", "capabilities": {"voice": True},
             "country": "IN", "region": "KA", "number_type": "Landline", "one_time_price": "0", "rental_price": "500", "currency": "INR"},
            {"sid": "AV2", "phone_number": "+918047112244", "friendly_name": "", "capabilities": {"voice": True},
             "country": "IN", "region": "KA", "number_type": "Landline", "one_time_price": "0", "rental_price": "600", "currency": "INR"},
        ]
        self.numbers: list[dict] = []
        self.import_fails = False
        self.outbound_ok = True
        self.outbound_message = "Exotel applet not enabled"
        self.remote_convs: list[dict] = []
        self.n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.n += 1
        p, m, host = req.url.path, req.method, req.url.host
        self.calls.append((m, p, req.content))
        if host == "api.in.exotel.com":
            if p.endswith("/Balance.json"):
                return httpx.Response(200, json={"Account": {"BalanceData": {"Balance": "100", "Currency": "INR"}}})
            if "/AvailablePhoneNumbers/" in p and m == "GET":
                from urllib.parse import parse_qs
                filters = parse_qs(req.url.query.decode())
                contains = filters.get("Contains", [""])[0]
                found = [n for n in self.catalogue if not contains or contains in n["phone_number"]]
                return httpx.Response(200, json={"available_phone_numbers": found})
            if p.endswith("/IncomingPhoneNumbers") and m == "GET":
                return httpx.Response(200, json={"page": 0, "page_size": 50, "incoming_phone_numbers": self.numbers})
            if p.endswith("/IncomingPhoneNumbers") and m == "POST":
                from urllib.parse import parse_qs
                form = parse_qs(req.content.decode())
                phone = form["PhoneNumber"][0]
                item = next((n for n in self.catalogue if n["phone_number"] == phone), None)
                if not item:
                    return httpx.Response(404, text="number unavailable")
                self.catalogue.remove(item)
                number = {**item, "sid": f"PN{len(self.numbers) + 1}", "phone_number": phone,
                          "friendly_name": form.get("FriendlyName", [item.get("friendly_name")])[0]}
                self.numbers.append(number)
                return httpx.Response(201, json={"incoming_phone_number": number})
            if "/IncomingPhoneNumbers/" in p and m == "PUT":
                return httpx.Response(200, json={"incoming_phone_number": {"sid": p.rsplit("/", 1)[1], "phone_number": "x"}})
            if "/IncomingPhoneNumbers/" in p and m == "DELETE":
                ref = p.rsplit("/", 1)[1]
                item = next((n for n in self.numbers if n["sid"] == ref), None)
                if item:
                    self.numbers.remove(item)
                    self.catalogue.append(item)
                return httpx.Response(204)
            return httpx.Response(404, text="nope")
        if p == "/v2/voices":
            return httpx.Response(200, json={"has_more": False, "voices": [{"voice_id": "v1", "name": "Ananya", "category": "premade",
                                                                           "labels": {"language": "en"}}]})
        if p == "/v1/convai/agents/create":
            return httpx.Response(200, json={"agent_id": f"agt_{self.n}"})
        if p.startswith("/v1/convai/agents/"):
            return httpx.Response(200, json={})
        if p == "/v1/convai/phone-numbers" and m == "POST":
            if self.import_fails:
                return httpx.Response(400, json={"detail": {"status": "invalid_exotel_credentials",
                                                               "message": "Exotel rejected the provided credentials."}})
            return httpx.Response(200, json={"phone_number_id": f"pn_ext_{self.n}"})
        if p.startswith("/v1/convai/phone-numbers/"):
            return httpx.Response(200, json={})
        if p == "/v1/convai/exotel/outbound-call":
            if not self.outbound_ok:
                return httpx.Response(200, json={"success": False, "message": self.outbound_message, "conversation_id": None, "callSid": None})
            return httpx.Response(200, json={"success": True, "message": "ok", "conversation_id": "conv_out_1", "callSid": "CA999"})
        if p == "/v1/convai/conversations":
            return httpx.Response(200, json={"conversations": [{"conversation_id": c["conversation_id"], "status": "done"} for c in self.remote_convs],
                                             "has_more": False})
        if p.startswith("/v1/convai/conversations/") and p.endswith("/audio"):
            return httpx.Response(200, content=b"ID3recording", headers={"content-type": "audio/mpeg"})
        if p.startswith("/v1/convai/conversations/"):
            cid = p.rsplit("/", 1)[1]
            return httpx.Response(200, json=next(c for c in self.remote_convs if c["conversation_id"] == cid))
        return httpx.Response(404, json={"detail": "unmocked " + p})

    def bodies(self, method: str, part: str) -> list[dict]:
        out = []
        for m, p, b in self.calls:
            if m == method and part in p and b:
                try:
                    out.append(json.loads(b))
                except ValueError:
                    out.append({"_form": b.decode()})
        return out

@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "voice_ai_api_key", "test-key")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    f = Fake()
    mock_http(f)
    return f


def _setup(client, email="owner@example.com", business="Acme Corp", plan="growth"):
    a = register(client, email, business)
    if plan:
        assert a.post("/api/v1/billing/subscription", json={"plan_code": plan, "billing_cycle": "monthly"}).status_code == 200
    assert a.get("/api/v1/connections/phone-system").status_code == 200
    return a


def _purchase(a, number="+918047112233"):
    r = a.post("/api/v1/numbers/purchase", json={"number": number, "country": "IN", "number_type": "Landline", "region": "KA"})
    assert r.status_code == 201, r.text
    return r.json()


def _active_agent(a):
    ag = a.post("/api/v1/agents", json={"template_key": "receptionist"}).json()
    r = a.post(f"/api/v1/agents/{ag['id']}/activate")
    assert r.status_code == 200, r.text
    return r.json()


def _clean(text: str):
    low = text.lower()
    for b in BRANDS:
        assert b not in low, b


def test_purchase_route_assign_and_test_call(client, fake):
    a = _setup(client)
    avail = a.get("/api/v1/numbers/available?country=IN&number_type=Landline&region=KA").json()
    assert [n["number"] for n in avail] == ["+918047112233", "+918047112244"]
    assert avail[0]["rental_price"] == "500" and avail[0]["currency"] == "INR"
    num = _purchase(a)
    assert num["routing_status"] == "ready" and num["status"] == "inactive"
    assert float(num["monthly_rental_cost"]) == 500 and num["cost_currency"] == "INR"
    lst = a.get("/api/v1/numbers").json()
    assert lst["routing"] == {"phone_system_connected": True, "flow_configured": True}
    put = fake.bodies("PUT", "/IncomingPhoneNumbers/PN1")[-1]["_form"]
    assert "start_voice%2F12345" in put
    imp = fake.bodies("POST", "/v1/convai/phone-numbers")[-1]
    assert imp["api_subdomain"] == "api.in.exotel.com" and imp["app_id"] == "12345" and imp["phone_number"] == "+918047112233"

    ag = _active_agent(a)
    r = a.put(f"/api/v1/numbers/{num['id']}/agent", json={"agent_id": ag["id"]})
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["agent"]["name"] == ag["name"]
    assert fake.bodies("PATCH", "/v1/convai/phone-numbers/")[-1]["agent_id"].startswith("agt_")
    _clean(json.dumps(a.get("/api/v1/numbers").json()))

    bad = a.post("/api/v1/calls/test", json={"number_id": num["id"], "to_number": "12"})
    assert bad.status_code == 422
    r = a.post("/api/v1/calls/test", json={"number_id": num["id"], "to_number": "98765 43210"})
    assert r.status_code == 201, r.text
    assert fake.bodies("POST", "/exotel/outbound-call")[-1]["to_number"] == "+919876543210"
    _clean(r.text)
    assert a.get("/api/v1/calls/live").json() == {"live": 1, "limit": 5}

    # post-call webhook closes the loop on the outbound call
    payload = {"type": "post_call_transcription", "data": {
        "conversation_id": "conv_out_1", "agent_id": fake.bodies("POST", "/agents/create") and _agent_ref(a, ag["id"]), "status": "done",
        "metadata": {"start_time_unix_secs": 1766000000, "call_duration_secs": 42,
                     "phone_call": {"type": "exotel", "direction": "outbound", "agent_number": "+918047112233",
                                    "external_number": "+919876543210", "call_sid": "CA999"}},
        "transcript": [{"role": "agent", "message": "Hello from Acme", "time_in_call_secs": 0},
                       {"role": "user", "message": "Hi", "time_in_call_secs": 2}],
        "analysis": {"call_successful": "success", "transcript_summary": "Test call went well."}}}
    assert _voice_webhook(client, payload).status_code == 200
    with SessionLocal() as db:
        rec = db.query(CallRecord).one()
        assert rec.status == "completed" and rec.duration_seconds == 42 and rec.purpose == "test"
        assert db.query(Conversation).count() == 1
    convs = a.get("/api/v1/conversations").json()
    assert convs["total"] == 1 and convs["items"][0]["channel"] == "phone" and convs["items"][0]["direction"] == "outbound"
    cid = convs["items"][0]["id"]
    d = a.get(f"/api/v1/conversations/{cid}").json()
    assert [t["message"] for t in d["transcript"]] == ["Hello from Acme", "Hi"] and d["summary"] == "Test call went well."
    assert d["has_recording"] and d["business_number"] == "+918047112233"
    _clean(json.dumps(d))
    rec = a.get(f"/api/v1/conversations/{cid}/recording")
    assert rec.status_code == 200 and rec.content == b"ID3recording"
    assert a.get("/api/v1/calls/live").json()["live"] == 0
    assert a.get("/api/v1/conversations?direction=inbound").json()["total"] == 0
    assert a.get("/api/v1/conversations?q=went well").json()["total"] == 1


@pytest.mark.parametrize(("region", "expected_host"), [("in", "api.in.exotel.com"), ("sg", "api.exotel.com")])
def test_exotel_trial_number_can_place_test_call_without_purchase(client, fake, monkeypatch, region, expected_host):
    a = _setup(client)
    # A stored account can retain the opposite region; deployment credentials are authoritative.
    monkeypatch.setattr(settings, "exotel_region", region)
    monkeypatch.setattr(settings, "exotel_trial_number", "+918888000001")
    with SessionLocal() as db:
        account = db.query(TelephonyAccount).one()
        account.region = "sg" if region == "in" else "in"
        account.status = "restricted"
        db.commit()
    number_list = a.get("/api/v1/numbers").json()
    source = number_list["test_call_source"]
    assert source == {"id": "trial_default", "number": "+918888000001", "label": "Trial caller ID"}
    assert number_list["test_call_source_error"] is None
    agent = _active_agent(a)

    response = a.post("/api/v1/calls/test", json={"number_id": "trial_default", "agent_id": agent["id"],
                                                 "to_number": "+919876543210"})
    assert response.status_code == 201, response.text
    imported = fake.bodies("POST", "/v1/convai/phone-numbers")[-1]
    assert imported["phone_number"] == "+918888000001" and imported["label"] == "Trial caller ID"
    assert imported["api_subdomain"] == expected_host
    outbound = fake.bodies("POST", "/v1/convai/exotel/outbound-call")[-1]
    assert outbound["agent_phone_number_id"].startswith("pn_ext_")

    with SessionLocal() as db:
        rec = db.query(CallRecord).one()
        assert rec.from_number == "+918888000001" and rec.phone_number_id is None and rec.purpose == "test"
    assert a.get("/api/v1/numbers").json()["items"] == []


def test_trial_call_reports_rejected_phone_credentials_without_internal_error(client, fake):
    a = _setup(client)
    agent = _active_agent(a)
    fake.import_fails = True

    response = a.post("/api/v1/calls/test", json={"number_id": "trial_default", "agent_id": agent["id"],
                                                  "to_number": "+919876543210"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "phone_credentials_invalid"
    assert "credentials configured for trial calls were rejected" in response.json()["error"]["message"].lower()
    assert not fake.bodies("POST", "/v1/convai/exotel/outbound-call")
    with SessionLocal() as db:
        assert db.query(CallRecord).count() == 0


def test_phone_test_assigns_a_usable_default_voice_to_an_older_draft(client, fake):
    a = _setup(client)
    agent = _active_agent(a)
    detail = a.get(f"/api/v1/agents/{agent['id']}").json()
    update = a.put(f"/api/v1/agents/{agent['id']}", json={
        "name": detail["name"], "language": detail["language"], "voice_id": None,
        "supported_languages": detail["supported_languages"], "language_voices": {},
        "first_message": detail["first_message"], "system_prompt": detail["system_prompt"],
        "settings": detail["settings"], "knowledge_base_ids": detail["knowledge_base_ids"],
    })
    assert update.status_code == 200 and update.json()["voice"] is None

    response = a.post("/api/v1/calls/test", json={"number_id": "trial_default", "agent_id": agent["id"],
                                                  "to_number": "+919876543210"})
    assert response.status_code == 201, response.text
    assert response.json()["voice_auto_assigned"] is True
    assert "default voice was assigned" in response.json()["message"].lower()
    synced = a.get(f"/api/v1/agents/{agent['id']}").json()
    assert synced["voice"] and synced["language_voices"][synced["language"]] == synced["voice"]["id"]
    assert synced["sync_status"] == "synced"
    assert fake.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]["tts"]["voice_id"] == "v1"


def _agent_ref(a, agent_id):
    from app.models import Agent
    with SessionLocal() as db:
        return db.query(Agent).execution_options(skip_tenant_filter=True).filter_by(id=agent_id).one().external_ref


def test_inbound_call_creates_record_from_webhook(client, fake):
    a = _setup(client)
    num = _purchase(a)
    ag = _active_agent(a)
    payload = {"type": "post_call_transcription", "data": {
        "conversation_id": "conv_in_1", "agent_id": _agent_ref(a, ag["id"]), "status": "done",
        "metadata": {"start_time_unix_secs": 1766000000, "call_duration_secs": 30,
                     "phone_call": {"type": "exotel", "direction": "inbound", "agent_number": "08047112233",
                                    "external_number": "+919811122233", "call_sid": "CAin"}},
        "transcript": [{"role": "agent", "message": "Hello", "time_in_call_secs": 0}], "analysis": {}}}
    assert _voice_webhook(client, payload).status_code == 200
    with SessionLocal() as db:
        rec = db.query(CallRecord).one()
        assert rec.direction == "inbound" and rec.from_number == "+919811122233" and rec.phone_number_id == num["id"]
        assert rec.purpose == "inbound" and rec.status == "completed"


def test_limits_and_validation(client, fake):
    a = _setup(client, plan=None)
    body = {"number": "+918047112233", "country": "IN", "number_type": "Landline", "region": "KA"}
    assert a.post("/api/v1/numbers/purchase", json=body).status_code == 402  # no plan
    a.post("/api/v1/billing/subscription", json={"plan_code": "starter", "billing_cycle": "monthly"})
    assert a.post("/api/v1/numbers/purchase", json={**body, "number": "+919999999999"}).status_code == 409  # not available
    num = _purchase(a)
    assert a.post("/api/v1/numbers/purchase", json={**body, "number": "+918047112244"}).status_code == 402  # starter: 1
    draft = a.post("/api/v1/agents", json={"name": "Draft"}).json()
    assert a.put(f"/api/v1/numbers/{num['id']}/agent", json={"agent_id": draft["id"]}).status_code == 409
    # A ready number can place a test call before inbound activation.
    r = a.post("/api/v1/calls/test", json={"number_id": num["id"], "agent_id": draft["id"], "to_number": "+919876543210"})
    assert r.status_code == 201, r.text


def test_concurrency_limit_and_failed_outbound(client, fake):
    a = _setup(client, plan="starter")  # 2 concurrent calls
    num = _purchase(a)
    ag = _active_agent(a)
    a.put(f"/api/v1/numbers/{num['id']}/agent", json={"agent_id": ag["id"]})
    fake.outbound_ok = False
    fake.outbound_message = "Exotel Connect API returned HTTP 403"
    r = a.post("/api/v1/calls/test", json={"number_id": num["id"], "to_number": "+919876543210"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "call_failed"
    assert "Exotel rejected this outbound call (403)" in r.json()["error"]["message"]
    assert "verify the destination number" in r.json()["error"]["message"]
    assert "voice streaming" not in r.json()["error"]["message"].lower()
    with SessionLocal() as db:
        failed_call = db.query(CallRecord).one()
        assert failed_call.status == "failed" and "403" in failed_call.failure_reason
    fake.outbound_ok = True
    with SessionLocal() as db:
        for i in range(2):
            db.add(CallRecord(workspace_id=a.workspace_id, direction="outbound", from_number="+918047112233",
                              to_number=f"+91980000000{i}", status="in_progress", started_at=utcnow()))
        db.commit()
    r = a.post("/api/v1/calls/test", json={"number_id": num["id"], "to_number": "+919876543210"})
    assert r.status_code == 429


def test_tenant_isolation_and_number_ownership(client, fake):
    a = _setup(client)
    num = _purchase(a)
    b = _setup(client, "b@example.com", "Other Co")
    avail = {n["number"]: n for n in b.get("/api/v1/numbers/available").json()}
    assert "+918047112233" not in avail and "+918047112244" in avail
    assert b.post("/api/v1/numbers/purchase", json={"number": "+918047112233", "country": "IN", "number_type": "Landline"}).status_code == 409
    assert b.get("/api/v1/numbers").json()["items"] == []
    assert b.put(f"/api/v1/numbers/{num['id']}/agent", json={"agent_id": None}).status_code == 404
    assert b.delete(f"/api/v1/numbers/{num['id']}").status_code == 404


def test_routing_failure_is_friendly_and_release(client, fake):
    a = _setup(client)
    fake.import_fails = True
    num = _purchase(a)
    n = a.get("/api/v1/numbers").json()["items"][0]
    assert n["routing_status"] == "failed" and n["routing_error"]
    _clean(n["routing_error"])
    fake.import_fails = False
    assert a.post(f"/api/v1/numbers/{num['id']}/sync").json()["routing_status"] == "ready"
    assert a.delete(f"/api/v1/numbers/{num['id']}").status_code == 200
    assert any(m == "DELETE" and "/v1/convai/phone-numbers/" in p for m, p, _ in fake.calls)
    assert a.get("/api/v1/numbers").json()["items"] == []
    # Provider release makes the number available for a new purchase.
    assert _purchase(a)["number"] == "+918047112233"


def test_sync_backfills_missed_conversations_and_closes_stale_calls(client, fake):
    a = _setup(client)
    ag = _active_agent(a)
    ref = _agent_ref(a, ag["id"])
    fake.remote_convs = [{"conversation_id": "conv_missed", "agent_id": ref, "status": "done",
                          "metadata": {"start_time_unix_secs": 1766000000, "call_duration_secs": 12},
                          "transcript": [{"role": "user", "message": "Hello?", "time_in_call_secs": 1}],
                          "analysis": {"transcript_summary": "Short call"}}]
    with SessionLocal() as db:
        db.add(CallRecord(workspace_id=a.workspace_id, direction="outbound", from_number="+1", to_number="+2",
                          status="ringing", started_at=utcnow() - timedelta(hours=5)))
        db.commit()
    r = a.post("/api/v1/conversations/sync")
    assert r.status_code == 200 and r.json()["stored"] == 1
    assert a.post("/api/v1/conversations/sync").json()["stored"] == 0  # idempotent
    items = a.get("/api/v1/conversations").json()["items"]
    assert items[0]["channel"] == "browser" and items[0]["summary"] == "Short call"
    with SessionLocal() as db:
        assert db.query(CallRecord).one().status == "failed"


def test_conversations_permission(client, fake):
    from app.models import Role, WorkspaceMember
    a = _setup(client)
    with SessionLocal() as db:
        m = db.query(WorkspaceMember).filter_by(workspace_id=a.workspace_id).one()
        m.role_id = db.query(Role).filter_by(key="viewer").one().id
        db.commit()
    assert a.get("/api/v1/conversations").status_code == 403
    assert a.get("/api/v1/numbers").status_code == 200
    assert a.post("/api/v1/numbers/purchase", json={"number": "+918047112233", "country": "IN", "number_type": "Landline"}).status_code == 403
