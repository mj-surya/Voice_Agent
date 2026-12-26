import re

from pydantic import BaseModel, ConfigDict, field_validator

E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


def normalize_phone(v: str | None, default_country: str = "IN") -> str | None:
    """Normalise to E.164. Accepts '+91 98765 43210', '09876543210', '9876543210' (IN default)."""
    if v is None or v == "":
        return None
    raw = re.sub(r"[\s\-().]", "", v)
    if raw.startswith("00"):
        raw = "+" + raw[2:]
    if not raw.startswith("+"):
        digits = raw.lstrip("0")
        if default_country == "IN" and len(digits) == 10:
            raw = "+91" + digits
        else:
            raw = "+" + digits
    if not E164_RE.match(raw):
        raise ValueError("Enter a valid phone number with country code, e.g. +91 98765 43210")
    return raw
