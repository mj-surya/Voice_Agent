from .client import client


def build_config(*, name: str, first_message: str | None, system_prompt: str | None, language: str = "en",
                 voice_ref: str | None = None, llm: str | None = None, temperature: float | None = None,
                 max_duration_seconds: int | None = None, advanced: dict | None = None) -> dict:
    prompt: dict = {"prompt": system_prompt or ""}
    if llm:
        prompt["llm"] = llm
    if temperature is not None:
        prompt["temperature"] = temperature
    conv: dict = {"agent": {"first_message": first_message or "", "language": language, "prompt": prompt}}
    if voice_ref:
        conv["tts"] = {"voice_id": voice_ref}
    if max_duration_seconds:
        conv["conversation"] = {"max_duration_seconds": max_duration_seconds}
    body = {"name": name, "conversation_config": conv}
    if advanced:
        _deep_merge(body, advanced)
    return body


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def create_agent(body: dict) -> str:
    return client().json("POST", "/v1/convai/agents/create", json=body)["agent_id"]


def get_agent(ref: str) -> dict:
    return client().json("GET", f"/v1/convai/agents/{ref}")


def update_agent(ref: str, body: dict) -> dict:
    return client().json("PATCH", f"/v1/convai/agents/{ref}", json=body, idempotent=True)


def delete_agent(ref: str) -> None:
    client().request("DELETE", f"/v1/convai/agents/{ref}")


def duplicate_agent(ref: str, name: str | None = None) -> str:
    return client().json("POST", f"/v1/convai/agents/{ref}/duplicate", json={"name": name} if name else {})["agent_id"]


def signed_url(ref: str) -> str:
    return client().json("GET", "/v1/convai/conversation/get-signed-url", params={"agent_id": ref})["signed_url"]
