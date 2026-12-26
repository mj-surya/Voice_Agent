"""Register customer numbers with the voice AI engine and place outbound calls through it."""
from .client import client


def import_number(*, phone_number: str, label: str, account_sid: str, api_key: str, api_token: str,
                  api_subdomain: str, app_id: str, agent_ref: str | None = None) -> str:
    body = {"provider": "exotel", "phone_number": phone_number, "label": label, "account_sid": account_sid,
            "api_key": api_key, "api_token": api_token, "api_subdomain": api_subdomain, "app_id": app_id}
    if agent_ref:
        body["agent_id"] = agent_ref
    return client().json("POST", "/v1/convai/phone-numbers", json=body)["phone_number_id"]


def assign_agent(number_ref: str, agent_ref: str | None) -> dict:
    return client().json("PATCH", f"/v1/convai/phone-numbers/{number_ref}", json={"agent_id": agent_ref}, idempotent=True)


def remove_number(number_ref: str) -> None:
    client().request("DELETE", f"/v1/convai/phone-numbers/{number_ref}")


def outbound_call(*, agent_ref: str, number_ref: str, to_number: str, dynamic_variables: dict | None = None) -> dict:
    body: dict = {"agent_id": agent_ref, "agent_phone_number_id": number_ref, "to_number": to_number}
    if dynamic_variables:
        body["conversation_initiation_client_data"] = {"dynamic_variables": dynamic_variables}
    res = client().json("POST", "/v1/convai/exotel/outbound-call", json=body, idempotent=False)
    return {"success": bool(res.get("success")), "message": res.get("message"),
            "conversation_ref": res.get("conversation_id"), "call_ref": res.get("callSid")}


def submit_batch(*, name: str, agent_ref: str, number_ref: str, recipients: list[dict],
                 scheduled_unix: int | None = None, timezone: str | None = None, concurrency: int | None = None) -> dict:
    body: dict = {"call_name": name, "agent_id": agent_ref, "agent_phone_number_id": number_ref, "recipients": recipients}
    if scheduled_unix:
        body["scheduled_time_unix"] = scheduled_unix
    if timezone:
        body["timezone"] = timezone
    if concurrency:
        body["target_concurrency_limit"] = concurrency
    return client().json("POST", "/v1/convai/batch-calling/submit", json=body, idempotent=False)
