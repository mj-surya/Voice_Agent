"""Encryption at rest for integration credentials (Fernet / AES-128-CBC + HMAC)."""
import base64
import json
import logging

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import settings

log = logging.getLogger(__name__)


def _fernet() -> Fernet:
    if settings.encryption_key:
        return Fernet(settings.encryption_key.encode())
    if settings.is_production:
        raise RuntimeError("ENCRYPTION_KEY is required in production")
    # Development fallback: derive a stable key from SECRET_KEY.
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"auralink-dev", info=b"credentials").derive(
        settings.secret_key.encode()
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_json(data: dict) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict:
    try:
        return json.loads(_fernet().decrypt(token.encode()))
    except InvalidToken as e:
        raise RuntimeError("Stored credentials could not be decrypted (encryption key changed?)") from e


def key_hint(secret: str) -> str:
    return f"…{secret[-4:]}" if secret and len(secret) >= 8 else "…"
