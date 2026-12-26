"""ExoPhone catalogue, purchase and account number management."""
from .client import TelephonyCredentials, client, v2


def _norm(n: dict) -> dict:
    caps = n.get("capabilities") or {}
    return {"ref": n.get("sid"), "number": n.get("phone_number"), "friendly_name": n.get("friendly_name"),
            "country": n.get("country"), "region": n.get("region"), "voice": bool(caps.get("voice", True)),
            "number_type": n.get("number_type"), "rental_price": n.get("rental_price"),
            "one_time_price": n.get("one_time_price"), "currency": n.get("currency")}


def list_available(creds: TelephonyCredentials, country: str, number_type: str, *, region: str | None = None,
                   contains: str | None = None, incoming_sms: bool = False) -> list[dict]:
    """Search the provider's purchasable catalogue for a country and number type."""
    params = {key: value for key, value in {"InRegion": region, "Contains": contains}.items() if value}
    if incoming_sms:
        params["IncomingSMS"] = "true"
    path = v2(creds, f"/AvailablePhoneNumbers/{country.upper()}/{number_type}")
    data = client(creds).json("GET", path, params=params)
    if isinstance(data, list):
        items = data
    else:
        items = (data.get("available_phone_numbers") or data.get("phone_numbers") or
                 data.get("available_numbers") or [])
    return [_norm(item) for item in items if isinstance(item, dict)]


def list_numbers(creds: TelephonyCredentials, page_size: int = 50) -> list[dict]:
    out, page = [], 0
    while True:  # documented paging params: Page (0-based), PageSize (default 50)
        data = client(creds).json("GET", v2(creds, "/IncomingPhoneNumbers"), params={"Page": page, "PageSize": page_size})
        items = data.get("incoming_phone_numbers") or []
        out.extend(_norm(n) for n in items)
        if len(items) < page_size or page > 50:
            return out
        page += 1


def get_number(creds: TelephonyCredentials, ref: str) -> dict:
    data = client(creds).json("GET", v2(creds, f"/IncomingPhoneNumbers/{ref}"))
    return _norm(data.get("incoming_phone_number") or data)


def purchase_number(creds: TelephonyCredentials, phone_number: str, friendly_name: str | None = None,
                    voice_url: str | None = None) -> dict:
    data = {"PhoneNumber": phone_number}
    if friendly_name:
        data["FriendlyName"] = friendly_name
    if voice_url:
        data["VoiceUrl"] = voice_url
    res = client(creds).json("POST", v2(creds, "/IncomingPhoneNumbers"), data=data)
    return _norm(res.get("incoming_phone_number") or res)


def release_number(creds: TelephonyCredentials, ref: str) -> None:
    """Release a number that was just purchased if local persistence failed."""
    client(creds).json("DELETE", v2(creds, f"/IncomingPhoneNumbers/{ref}"))


def flow_url(creds: TelephonyCredentials, app_id: str) -> str:
    return f"http://my.exotel.com/{creds.account_sid}/exoml/start_voice/{app_id}"


def assign_flow(creds: TelephonyCredentials, ref: str, app_id: str) -> dict:
    """Point a number at Auralink's platform-owned AI flow."""
    url = flow_url(creds, app_id)
    res = client(creds).json("PUT", v2(creds, f"/IncomingPhoneNumbers/{ref}"), data={"VoiceUrl": url})
    return _norm(res.get("incoming_phone_number") or res)
