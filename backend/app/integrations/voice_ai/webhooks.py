"""Post-call webhook verification: header `ElevenLabs-Signature: t=<ts>,v0=<hex>`,
v0 = HMAC-SHA256(secret, f"{t}.{raw_body}")."""
import hashlib
import hmac
import time

from app.core.config import settings

TOLERANCE_SECONDS = 30 * 60


def verify_signature(raw_body: bytes, header: str | None, secret: str | None = None, now: float | None = None) -> bool:
    secret = secret if secret is not None else settings.voice_ai_webhook_secret
    if not secret or not header:
        return False
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    ts, sig = parts.get("t"), parts.get("v0")
    if not ts or not sig or not ts.isdigit():
        return False
    if abs((now or time.time()) - int(ts)) > TOLERANCE_SECONDS:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)
