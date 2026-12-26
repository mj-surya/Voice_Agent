"""Telephony provider client. Docs verified 2026-12 (see docs/internal/PROVIDER_API_NOTES.md).

Auth: HTTP Basic (api_key, api_token). Hosts: India api.in.exotel.com, Singapore api.exotel.com.
"""
from dataclasses import dataclass

from ..base import HttpClient

REGIONS = {"in": "api.in.exotel.com", "sg": "api.exotel.com"}


@dataclass(frozen=True)
class TelephonyCredentials:
    account_sid: str
    api_key: str
    api_token: str
    region: str = "in"

    @property
    def host(self) -> str:
        return REGIONS.get(self.region, REGIONS["in"])

    @classmethod
    def from_dict(cls, d: dict) -> "TelephonyCredentials":
        return cls(d["account_sid"], d["api_key"], d["api_token"], d.get("region", "in"))

    def to_dict(self) -> dict:
        return {"account_sid": self.account_sid, "api_key": self.api_key, "api_token": self.api_token, "region": self.region}


def client(creds: TelephonyCredentials, timeout: float = 30.0) -> HttpClient:
    return HttpClient("telephony", f"https://{creds.host}", auth=(creds.api_key, creds.api_token), timeout=timeout)


def v1(creds: TelephonyCredentials, path: str) -> str:
    return f"/v1/Accounts/{creds.account_sid}{path}"


def v2(creds: TelephonyCredentials, path: str) -> str:
    return f"/v2_beta/Accounts/{creds.account_sid}{path}"
