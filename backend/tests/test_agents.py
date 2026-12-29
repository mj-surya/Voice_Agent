"""Phase 2: Agent Studio, voice library and knowledge base, with the voice AI engine mocked."""
import json

import httpx
import pytest

from app.core.config import settings
from conftest import mock_http, register

BRANDS = ("elevenlabs", "exotel", "razorpay", "xi-api-key", "storage.googleapis")


class FakeEngine:
    def __init__(self):
        self.calls: list[tuple[str, str, bytes]] = []
        self.fail_kb = False
        self.missing_agent_refs: set[str] = set()
        self.n = 0
        self.tier = "creator"

    def __call__(self, req: httpx.Request) -> httpx.Response:
        p, m = req.url.path, req.method
        self.calls.append((m, str(req.url), req.content))
        self.n += 1
        if p == "/v1/convai/agents/create":
            return httpx.Response(200, json={"agent_id": f"agt_{self.n}"})
        if p == "/v1/user":
            return httpx.Response(200, json={"subscription": {"tier": self.tier}})
        if p.startswith("/v1/convai/agents/") and m in ("PATCH", "DELETE"):
            if m == "PATCH" and p.rsplit("/", 1)[-1] in self.missing_agent_refs:
                return httpx.Response(404, json={"detail": "Agent not found"})
            return httpx.Response(200, json={})
        if p == "/v1/convai/conversation/get-signed-url":
            return httpx.Response(200, json={"signed_url": "wss://engine.invalid/conv?token=abc"})
        if p == "/v2/voices":
            return httpx.Response(200, json={"has_more": False, "voices": [
                {"voice_id": "v_ana", "name": "Ananya", "category": "premade", "preview_url": "https://cdn.invalid/ana.mp3",
                 "labels": {"language": "en", "gender": "female", "accent": "indian"}},
                {"voice_id": "v_raj", "name": "Raj", "category": "premade", "preview_url": None,
                 "labels": {"language": "hi", "gender": "male"}},
                {"voice_id": "v_es", "name": "Lucia", "category": "professional", "preview_url": None,
                 "labels": {"gender": "female"}, "verified_languages": [{"language": "es", "model_id": "eleven_multilingual_v2"}]}]})
        if p == "/v1/shared-voices":
            language = req.url.params.get("language")
            if language == "fr":
                return httpx.Response(200, json={"has_more": False, "voices": [
                    {"public_owner_id": "owner_fr", "voice_id": "v_fr", "name": "Claire", "category": "professional",
                     "language": "fr", "gender": "Female", "accent": "French", "free_users_allowed": True,
                     "preview_url": "https://cdn.invalid/claire.mp3"},
                ], "total_count": 1})
            if req.url.params.get("search") in ("Blocked", "Allowed"):
                return httpx.Response(200, json={"has_more": False, "voices": [
                    {"public_owner_id": "owner_blocked", "voice_id": "v_blocked", "name": "Blocked voice",
                     "category": "professional", "language": language or "ta",
                     "free_users_allowed": req.url.params.get("search") == "Allowed",
                     "preview_url": "https://cdn.invalid/blocked.mp3"},
                ], "total_count": 1})
            if language in ("hi", "ta") or req.url.params.get("search") == "Mira":
                return httpx.Response(200, json={"has_more": False, "voices": [
                    {"public_owner_id": "owner_multi", "voice_id": "v_multi", "name": "Mira", "category": "professional",
                     "language": "en", "gender": "Female", "accent": "Indian", "preview_url": "https://cdn.invalid/mira.mp3",
                     "free_users_allowed": True,
                     "verified_languages": [{"language": "en", "model_id": "eleven_multilingual_v2"},
                                             {"language": "hi", "model_id": "eleven_multilingual_v2"},
                                             {"language": "ta", "model_id": "eleven_multilingual_v2"}]},
                ], "total_count": 1})
            return httpx.Response(200, json={"has_more": False, "voices": [], "total_count": 0})
        if req.url.host == "cdn.invalid":
            return httpx.Response(200, content=b"ID3preview")
        if p.startswith("/v1/text-to-speech/"):
            return httpx.Response(200, content=b"ID3speech")
        if p.startswith("/v1/convai/knowledge-base/") and m == "POST":
            if self.fail_kb:
                return httpx.Response(422, json={"detail": {"message": "could not parse"}})
            return httpx.Response(200, json={"id": f"kb_{self.n}"})
        if p.startswith("/v1/convai/knowledge-base/") and m == "DELETE":
            return httpx.Response(200, json={})
        if p == "/v1/voices/add":
            return httpx.Response(200, json={"voice_id": "v_clone", "requires_verification": False})
        if p == "/v1/voices/add/owner_fr/v_fr" and m == "POST":
            return httpx.Response(200, json={"voice_id": "v_fr_account"})
        if p.startswith("/v1/voices/") and m == "DELETE":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404, json={"detail": "unmocked " + p})

    def bodies(self, method: str, path_part: str) -> list[dict]:
        return [json.loads(b) for m, u, b in self.calls if m == method and path_part in u and b]


@pytest.fixture
def engine(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "voice_ai_api_key", "test-key")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    from app.services import agents as agent_service
    monkeypatch.setattr(agent_service, "_VOICE_ACCOUNT_TIER", None)
    monkeypatch.setattr(agent_service, "_VOICE_ACCOUNT_CHECKED_AT", 0.0)
    e = FakeEngine()
    mock_http(e)
    return e


def _clean(text: str):
    low = text.lower()
    for b in BRANDS:
        assert b not in low, b
    assert "agt_" not in text and "v_ana" not in text and "test-key" not in text


def test_templates_and_create_from_template(client, engine):
    a = register(client, business="Sunrise Dental")
    t = a.get("/api/v1/agents/templates").json()
    assert len(t) == 12 and "Sunrise Dental" in t[0]["first_message"]
    r = a.post("/api/v1/agents", json={"template_key": "appointment_booking"})
    assert r.status_code == 201, r.text
    ag = r.json()
    assert ag["sync_status"] == "synced" and ag["voice"]["name"] in ("Ananya", "Raj")
    assert "Sunrise Dental" in ag["first_message"] and ag["current_version"] == 1
    _clean(r.text)
    body = engine.bodies("POST", "/agents/create")[0]
    assert body["conversation_config"]["agent"]["prompt"]["llm"] == "gpt-4o-mini"
    assert body["conversation_config"]["turn"]["turn_timeout"] == 7
    assert "preferred_date" in body["platform_settings"]["data_collection"]


def test_plan_limit_on_agents(client, engine):
    a = register(client)
    assert a.post("/api/v1/agents", json={"name": "One"}).status_code == 201
    assert a.post("/api/v1/agents", json={"name": "Two"}).status_code == 402


def test_update_versions_restore_and_activation(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Blank"}).json()
    act = a.post(f"/api/v1/agents/{ag['id']}/activate")
    assert act.status_code == 409 and act.json()["error"]["details"]["problems"]
    payload = {"name": "Front desk", "language": "en", "voice_id": ag["voice"]["id"], "first_message": "Hi there!",
               "system_prompt": "You are the receptionist. Answer questions politely and take messages.",
               "settings": {"personality": "Calm", "turn_timeout": 10}, "knowledge_base_ids": [], "version_note": "v2"}
    r = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert r.status_code == 200 and r.json()["current_version"] == 2
    patch = engine.bodies("PATCH", "/v1/convai/agents/")[-1]
    assert "Personality: Calm." in patch["conversation_config"]["agent"]["prompt"]["prompt"]
    assert patch["conversation_config"]["turn"]["turn_timeout"] == 10
    assert a.post(f"/api/v1/agents/{ag['id']}/activate").json()["status"] == "active"
    assert a.delete(f"/api/v1/agents/{ag['id']}").status_code == 409  # must deactivate first
    vs = a.get(f"/api/v1/agents/{ag['id']}/versions").json()
    assert [v["version"] for v in vs] == [2, 1]
    r = a.post(f"/api/v1/agents/{ag['id']}/versions/1/restore").json()
    assert r["name"] == "Blank" and r["current_version"] == 3 and r["status"] == "inactive"  # restored draft is incomplete


def test_sync_recreates_agent_missing_from_new_voice_account(client, engine):
    from app.core.db import SessionLocal
    from app.models import Agent

    a = register(client)
    created = a.post("/api/v1/agents", json={"name": "Recovered agent"}).json()
    with SessionLocal() as db:
        agent = db.get(Agent, created["id"])
        agent.external_ref = "agt_from_previous_account"
        agent.sync_status = "failed"
        db.commit()
    engine.missing_agent_refs.add("agt_from_previous_account")

    response = a.post(f"/api/v1/agents/{created['id']}/sync")

    assert response.status_code == 200, response.text
    assert response.json()["sync_status"] == "synced"
    with SessionLocal() as db:
        assert db.get(Agent, created["id"]).external_ref != "agt_from_previous_account"
    assert len(engine.bodies("POST", "/agents/create")) == 2


def test_multilingual_agent_uses_default_and_language_specific_voices(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Multilingual desk"}).json()
    voices = a.get("/api/v1/voices").json()["items"]
    english = next(v for v in voices if v["language"] == "en")
    hindi = next(v for v in voices if v["language"] == "hi")
    payload = {"name": "Multilingual desk", "language": "en", "supported_languages": ["en", "hi"],
               "language_voices": {"en": english["id"], "hi": hindi["id"]}, "voice_id": english["id"],
               "first_message": "Hello!", "system_prompt": "Help callers and switch to Hindi when they use it.",
               "settings": ag["settings"], "knowledge_base_ids": []}
    r = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["language"] == "en"
    assert r.json()["supported_languages"] == ["en", "hi"]
    assert r.json()["language_voices"] == {"en": english["id"], "hi": hindi["id"]}
    body = engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]
    assert body["agent"]["language"] == "en"
    assert body["tts"]["model_id"] == "eleven_v4_turbo"
    assert "speed" not in body["tts"]
    assert body["language_presets"]["hi"]["overrides"]["tts"]["voice_id"] == "v_raj"
    assert body["language_presets"]["hi"]["overrides"]["tts"]["model_id"] == "eleven_v4_turbo"
    assert body["agent"]["prompt"]["built_in_tools"]["language_detection"]["name"] == "language_detection"
    assert "Hindi" in body["agent"]["prompt"]["prompt"]


def test_multilingual_agent_requires_default_in_supported_languages(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Multilingual desk"}).json()
    r = a.put(f"/api/v1/agents/{ag['id']}", json={"name": "Multilingual desk", "language": "en",
               "supported_languages": ["hi"], "voice_id": ag["voice"]["id"], "settings": ag["settings"]})
    assert r.status_code == 422


def test_multilingual_agent_only_requires_a_default_voice(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Multilingual desk"}).json()
    voice = ag["voice"]
    payload = {"name": "Multilingual desk", "language": "en", "supported_languages": ["en", "hi"],
               "language_voices": {"en": voice["id"]}, "voice_id": voice["id"],
               "first_message": "Hello!", "system_prompt": "Help callers in English and Hindi.",
               "settings": ag["settings"], "knowledge_base_ids": []}
    r = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["language_voices"] == {"en": voice["id"]}
    assert "Choose a voice for every supported language." not in r.json()["activation_problems"]
    config = engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]
    assert config["language_presets"]["hi"]["overrides"]["tts"] == {"model_id": "eleven_v4_turbo"}


def test_multilingual_agent_uses_wide_language_model_without_optional_voice(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Tamil desk"}).json()
    voice = ag["voice"]
    payload = {"name": "Tamil desk", "language": "ta", "supported_languages": ["ta", "te"],
               "language_voices": {"ta": voice["id"]}, "voice_id": voice["id"],
               "first_message": "வணக்கம்!", "system_prompt": "Help callers in Tamil and Telugu.",
               "settings": ag["settings"], "knowledge_base_ids": []}
    r = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["language_voices"] == {"ta": voice["id"]}
    config = engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]
    assert config["tts"]["model_id"] == "eleven_v4_turbo"
    assert "speed" not in config["tts"]
    assert config["language_presets"]["te"]["overrides"]["tts"] == {"model_id": "eleven_v4_turbo"}


def test_voice_library_lists_multilingual_shared_voices_by_each_verified_language(client, engine):
    a = register(client)
    response = a.get("/api/v1/voices?language=ta")
    assert response.status_code == 200, response.text
    voice = response.json()["items"][0]
    assert voice["name"] == "Mira"
    assert voice["languages"] == ["en", "hi", "ta"]
    assert response.json()["total"] == 1
    searched = a.get("/api/v1/voices?language=hi&q=Mira")
    assert searched.status_code == 200 and searched.json()["items"][0]["id"] == voice["id"]


def test_voice_blocked_for_free_provider_plan_is_not_selectable(client, engine):
    engine.tier = "free"
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Voice plan check"}).json()
    listing = a.get("/api/v1/voices?language=ta&q=Blocked")
    assert listing.status_code == 200
    voice = listing.json()["items"][0]
    assert voice["is_usable"] is False
    allowed_by_voice_owner = a.get("/api/v1/voices?language=ta&q=Allowed").json()["items"][0]
    assert allowed_by_voice_owner["is_usable"] is False  # free provider accounts cannot use shared voices via API
    payload = {"name": "Voice plan check", "language": "en", "voice_id": voice["id"],
               "supported_languages": ["en"], "settings": ag["settings"]}
    response = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert response.status_code == 422
    assert "connected voice account" in response.json()["error"]["details"]["fields"]["voice_id"]


def test_validation_errors(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "X1"}).json()
    r = a.put(f"/api/v1/agents/{ag['id']}", json={"name": "X1", "voice_id": "nope", "settings": {}})
    assert r.status_code == 422
    r = a.put(f"/api/v1/agents/{ag['id']}", json={"name": "X1", "settings": {"temperature": 5}})
    assert r.status_code == 422


def test_engine_not_configured_keeps_draft(client, monkeypatch):
    monkeypatch.setattr(settings, "voice_ai_api_key", "")
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Offline"}).json()
    assert ag["sync_status"] == "pending"
    assert any("voice engine" in p for p in ag["activation_problems"])
    r = a.post(f"/api/v1/agents/{ag['id']}/test-session", json={"mode": "voice"})
    assert r.status_code == 409


def test_test_session_and_preview(client, engine):
    a = register(client)
    ag = a.post("/api/v1/agents", json={"template_key": "receptionist"}).json()
    r = a.post(f"/api/v1/agents/{ag['id']}/test-session", json={"mode": "text"})
    assert r.status_code == 200 and r.json()["connection_url"].startswith("wss://")
    sid = r.json()["session_id"]
    assert a.post(f"/api/v1/agents/{ag['id']}/test-session/{sid}/result", json={"rating": "good", "messages": 4}).status_code == 200
    p = a.post(f"/api/v1/agents/{ag['id']}/preview-greeting", json={})
    assert p.status_code == 200 and p.headers["content-type"] == "audio/mpeg" and p.content == b"ID3speech"


def test_duplicate_and_tenant_isolation(client, engine):
    a = register(client)
    b = register(client, "b@example.com", "Other Co")
    ag = a.post("/api/v1/agents", json={"name": "Mine"}).json()
    assert b.get(f"/api/v1/agents/{ag['id']}").status_code == 404
    assert b.put(f"/api/v1/agents/{ag['id']}", json={"name": "Hijack", "settings": {}}).status_code == 404
    assert b.get("/api/v1/agents").json() == []
    # plan limit is 1 without a subscription, so duplicating is blocked for A
    assert a.post(f"/api/v1/agents/{ag['id']}/duplicate").status_code == 402


def test_viewer_cannot_manage(client, engine):
    from app.core.db import SessionLocal
    from app.models import Role, WorkspaceMember
    a = register(client)
    ag = a.post("/api/v1/agents", json={"name": "Agent"}).json()
    with SessionLocal() as db:
        m = db.query(WorkspaceMember).filter_by(workspace_id=a.workspace_id).one()
        m.role_id = db.query(Role).filter_by(key="viewer").one().id
        db.commit()
    assert a.get("/api/v1/agents").status_code == 200
    assert a.put(f"/api/v1/agents/{ag['id']}", json={"name": "Nope", "settings": {}}).status_code == 403
    assert a.post("/api/v1/knowledge-bases", json={"name": "KB"}).status_code == 403


def test_voice_library_preview_and_speak(client, engine):
    a = register(client)
    r = a.get("/api/v1/voices?language=en")
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 1 and d["items"][0]["name"] == "Ananya" and d["items"][0]["has_preview"]
    assert {"hi", "es", "fr"} <= set(d["facets"]["languages"])
    _clean(r.text)
    vid = d["items"][0]["id"]
    p = a.get(f"/api/v1/voices/{vid}/preview")
    assert p.status_code == 200 and p.content == b"ID3preview"
    s = a.post(f"/api/v1/voices/{vid}/speak", json={"text": "Namaste"})
    assert s.status_code == 200 and s.content == b"ID3speech"


def test_voice_library_loads_shared_voices_for_selected_language(client, engine):
    a = register(client)
    r = a.get("/api/v1/voices?language=fr")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["name"] == "Claire"
    assert r.json()["items"][0]["language"] == "fr"
    assert any("/v1/shared-voices" in url and "language=fr" in url for _, url, _ in engine.calls)

    ag = a.post("/api/v1/agents", json={"name": "French agent"}).json()
    voice = r.json()["items"][0]
    payload = {"name": "French agent", "language": "fr", "supported_languages": ["fr"],
               "language_voices": {"fr": voice["id"]}, "voice_id": voice["id"], "first_message": "Bonjour!",
               "system_prompt": "Help callers in French with their questions and requests.",
               "settings": ag["settings"], "knowledge_base_ids": []}
    updated = a.put(f"/api/v1/agents/{ag['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    assert any(m == "POST" and "/v1/voices/add/owner_fr/v_fr" in url for m, url, _ in engine.calls)
    assert engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]["tts"]["voice_id"] == "v_fr_account"


def test_voice_clone_requires_consent_and_valid_audio(client, engine):
    a = register(client)
    mp3 = b"ID3" + b"\x00" * 20000
    files = [("samples", ("me.mp3", mp3, "audio/mpeg"))]
    r = a.post("/api/v1/voices/clone", data={"name": "My voice", "consent": "false", "consent_name": "Asha"}, files=files)
    assert r.status_code == 422
    r = a.post("/api/v1/voices/clone", data={"name": "My voice", "consent": "true", "consent_name": "Asha"},
               files=[("samples", ("me.mp3", b"not audio" * 3000, "audio/mpeg"))])
    assert r.status_code == 422
    r = a.post("/api/v1/voices/clone", data={"name": "My voice", "consent": "true", "consent_name": "Asha"}, files=files)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["is_cloned"] and v["category"] == "cloned"
    _clean(r.text)
    b = register(client, "b@example.com", "Other Co")
    assert b.get(f"/api/v1/voices/{v['id']}/preview").status_code == 404
    assert all(i["id"] != v["id"] for i in b.get("/api/v1/voices").json()["items"])
    logs = a.get("/api/v1/audit-logs").json()
    assert any(l["action"] == "voice.cloned" for l in (logs["items"] if isinstance(logs, dict) else logs))
    assert a.delete(f"/api/v1/voices/{v['id']}").status_code == 200


def test_knowledge_base_flow_and_agent_attach(client, engine):
    a = register(client)
    kb = a.post("/api/v1/knowledge-bases", json={"name": "Clinic info"}).json()
    t = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/text",
               json={"name": "Hours", "text": "We are open Monday to Saturday, 9am to 7pm."})
    assert t.status_code == 201 and t.json()["status"] == "ready"
    f = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/faq",
               json={"items": [{"question": "Do you take insurance?", "answer": "Yes, most major insurers."}]})
    assert f.json()["status"] == "ready"
    up = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/files",
                files=[("files", ("menu.txt", b"Cleaning: Rs 800\nWhitening: Rs 5000\n", "text/plain")),
                       ("files", ("price.pdf", b"%PDF-1.4 fake", "application/pdf"))])
    assert up.status_code == 201 and len(up.json()) == 2
    bad = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/files",
                 files=[("files", ("evil.pdf", b"MZ\x90\x00binary", "application/pdf"))])
    assert bad.status_code == 422
    exe = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/files", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))])
    assert exe.status_code == 422
    full = a.get(f"/api/v1/knowledge-bases/{kb['id']}").json()
    assert full["counts"]["ready"] == 4
    _clean(json.dumps(full))

    ag = a.post("/api/v1/agents", json={"template_key": "hospital_enquiry"}).json()
    payload = {**{k: ag[k] for k in ("name", "language", "first_message", "system_prompt", "settings")},
               "voice_id": ag["voice"]["id"], "knowledge_base_ids": [kb["id"]]}
    assert a.put(f"/api/v1/agents/{ag['id']}", json=payload).status_code == 200
    kbs = engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]["agent"]["prompt"]["knowledge_base"]
    assert len(kbs) == 4 and {k["type"] for k in kbs} == {"text", "file"}

    doc_id = full["documents"][0]["id"]
    assert a.delete(f"/api/v1/knowledge-bases/documents/{doc_id}").status_code == 200
    kbs = engine.bodies("PATCH", "/v1/convai/agents/")[-1]["conversation_config"]["agent"]["prompt"]["knowledge_base"]
    assert len(kbs) == 3  # agent re-synced without the deleted document

    b = register(client, "b@example.com", "Other Co")
    assert b.get(f"/api/v1/knowledge-bases/{kb['id']}").status_code == 404
    other_payload = {**payload, "knowledge_base_ids": [kb["id"]]}
    bag = b.post("/api/v1/agents", json={"name": "B agent"}).json()
    other_payload["voice_id"] = bag["voice"]["id"]
    assert b.put(f"/api/v1/agents/{bag['id']}", json=other_payload).status_code == 422  # can't attach A's KB


def test_knowledge_failure_and_retry(client, engine):
    a = register(client)
    kb = a.post("/api/v1/knowledge-bases", json={"name": "Site"}).json()
    engine.fail_kb = True
    d = a.post(f"/api/v1/knowledge-bases/{kb['id']}/documents/url", json={"url": "https://example.com/about"}).json()
    assert d["status"] == "failed" and d["can_retry"] and "parse" not in d["error_message"]
    engine.fail_kb = False
    r = a.post(f"/api/v1/knowledge-bases/documents/{d['id']}/retry")
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert a.delete(f"/api/v1/knowledge-bases/{kb['id']}").status_code == 200
    assert a.get("/api/v1/knowledge-bases").json() == []
