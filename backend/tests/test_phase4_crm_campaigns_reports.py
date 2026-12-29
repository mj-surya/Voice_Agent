from datetime import datetime, timezone

import pytest

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import CampaignContact, Contact, SuppressionEntry
from conftest import mock_http, register
from test_calls import Fake, _active_agent, _purchase, _setup


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "voice_ai_api_key", "test-key")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    provider = Fake()
    mock_http(provider)
    return provider


def test_contact_create_import_tags_and_opt_out(client):
    actor = register(client)
    created = actor.post("/api/v1/contacts", json={
        "first_name": "Mina", "phone_e164": "98765 43210", "email": "mina@example.com", "tags": ["new lead", "Retail"],
        "consent_source": "website", "consent_at": "2026-12-20T10:00:00Z",
    })
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["phone_e164"] == "+919876543210" and item["tags"] == ["new lead", "retail"]
    assert actor.post("/api/v1/contacts", json={"phone_e164": "+919876543210"}).status_code == 409

    imported = actor.post("/api/v1/contacts/import", data={"mapping": '{"phone_e164":"Mobile","first_name":"Name","tags":"Labels"}'},
                          files={"file": ("contacts.csv", "Mobile,Name,Labels\n9876543211,Ravi,lead;retail\nnot-a-number,Bad,x\n", "text/csv")})
    assert imported.status_code == 200, imported.text
    assert imported.json()["created"] == 1 and imported.json()["invalid"] == 1
    found = actor.get("/api/v1/contacts", params={"tag": "retail"}).json()
    assert found["total"] == 1
    opted = actor.post(f"/api/v1/contacts/{item['id']}/opt-out", json={"reason": "Requested by contact"})
    assert opted.status_code == 200 and opted.json()["opt_out"] is True
    assert actor.get("/api/v1/contacts/suppressions").json()[0]["phone_e164"] == "+919876543210"


def test_contact_list_counts_without_distinct_json_comparison(client):
    actor = register(client)
    first = actor.post("/api/v1/contacts", json={"phone_e164": "+12025550101", "tags": ["demo"]})
    second = actor.post("/api/v1/contacts", json={"phone_e164": "+12025550102", "tags": ["demo"]})
    assert first.status_code == second.status_code == 201

    # PostgreSQL JSON columns do not support equality, so a DISTINCT over full Contact
    # rows fails when the list endpoint counts its filtered subquery.
    with SessionLocal() as db:
        for contact_id in (first.json()["id"], second.json()["id"]):
            contact = db.get(Contact, contact_id)
            contact.attributes = {"import_source": "regression-test"}
        db.commit()

    page = actor.get("/api/v1/contacts", params={"tag": "demo", "limit": 1})
    assert page.status_code == 200, page.text
    assert page.json()["total"] == 2
    assert len(page.json()["items"]) == 1


def test_campaign_requires_consent_and_honors_suppression(client, fake):
    actor = _setup(client)
    agent = _active_agent(actor)
    imported = _purchase(actor)
    number = actor.put(f"/api/v1/numbers/{imported['id']}/agent", json={"agent_id": agent["id"], "direction": "both"})
    assert number.status_code == 200, number.text
    contacts = [
        actor.post("/api/v1/contacts", json={"phone_e164": "+919876543210"}).json(),
        actor.post("/api/v1/contacts", json={"phone_e164": "+919876543211", "consent_source": "web form",
                                              "consent_at": "2026-12-20T10:00:00Z"}).json(),
    ]
    actor.post("/api/v1/contacts/suppressions", json={"phone_e164": "+919876543211", "reason": "Opted out"})
    campaign = actor.post("/api/v1/campaigns", json={"name": "Consent check", "agent_id": agent["id"],
        "phone_number_id": imported["id"], "contact_ids": [c["id"] for c in contacts], "max_concurrency": 1,
        "window_end": "23:59"})
    assert campaign.status_code == 201, campaign.text
    started = actor.post(f"/api/v1/campaigns/{campaign.json()['id']}/start")
    assert started.status_code == 200, started.text
    detail = actor.get(f"/api/v1/campaigns/{campaign.json()['id']}").json()
    assert detail["progress"]["skipped"] == 2
    assert not fake.bodies("POST", "/v1/convai/exotel/outbound-call")


def test_campaign_draft_can_be_saved_without_number_but_cannot_start(client, fake):
    actor = _setup(client)
    agent = _active_agent(actor)
    contact = actor.post("/api/v1/contacts", json={"phone_e164": "+12025550101"}).json()
    campaign = actor.post("/api/v1/campaigns", json={"name": "Draft without number", "agent_id": agent["id"],
        "contact_ids": [contact["id"]]})
    assert campaign.status_code == 201, campaign.text
    assert campaign.json()["status"] == "draft"
    assert campaign.json()["phone_number_id"] is None
    assert campaign.json()["total"] == 1

    started = actor.post(f"/api/v1/campaigns/{campaign.json()['id']}/start")
    assert started.status_code == 409
    assert started.json()["error"]["code"] == "number_not_ready"
    assert not fake.bodies("POST", "/v1/convai/exotel/outbound-call")


def test_campaign_dispatches_consented_contact_and_reports_settings(client, fake):
    actor = _setup(client)
    agent = _active_agent(actor)
    imported = _purchase(actor)
    assert actor.put(f"/api/v1/numbers/{imported['id']}/agent", json={"agent_id": agent["id"], "direction": "both"}).status_code == 200
    contact = actor.post("/api/v1/contacts", json={"phone_e164": "+919876543210", "consent_source": "web form",
                                                    "consent_at": "2026-12-20T10:00:00Z"}).json()
    campaign = actor.post("/api/v1/campaigns", json={"name": "Consented", "agent_id": agent["id"],
        "phone_number_id": imported["id"], "contact_ids": [contact["id"]], "max_concurrency": 1,
        "window_end": "23:59"})
    assert campaign.status_code == 201, campaign.text
    started = actor.post(f"/api/v1/campaigns/{campaign.json()['id']}/start")
    assert started.status_code == 200, started.text
    assert actor.get(f"/api/v1/campaigns/{campaign.json()['id']}").json()["progress"]["in_progress"] == 1
    assert fake.bodies("POST", "/v1/convai/exotel/outbound-call")[-1]["to_number"] == "+919876543210"

    saved = actor.put("/api/v1/reports/settings", json={"enabled": True, "recipients": ["owner@example.com"],
        "per_call": True, "daily": True, "weekly": False, "agent_ids": [agent["id"]]})
    assert saved.status_code == 200, saved.text
    data = actor.get("/api/v1/reports/analytics").json()
    assert data["calls"] == 1 and data["minutes"] == 0
    assert saved.json()["agents"][0]["send_email_report"] is True
