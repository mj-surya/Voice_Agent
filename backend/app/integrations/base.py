"""Shared HTTP plumbing for provider adapters: timeouts, retries with backoff, error normalisation, safe logging.

Provider-specific names stay inside app.integrations; everything above this layer sees ProviderError kinds only.
"""
import logging
import random
import time
from dataclasses import dataclass, field

import httpx

from app.core.logging import correlation_id, scrub

log = logging.getLogger("auralink.integrations")

# Normalised error kinds (mapped to customer-friendly text in errors.py)
AUTH, PERMISSION, NOT_FOUND, VALIDATION, RATE_LIMITED, INSUFFICIENT_BALANCE, CONCURRENCY, UNAVAILABLE, NETWORK, \
    NOT_CONFIGURED, UNKNOWN = ("auth", "permission", "not_found", "validation", "rate_limited", "insufficient_balance",
                               "concurrency", "unavailable", "network", "not_configured", "unknown")


@dataclass
class ProviderError(Exception):
    kind: str
    service: str  # "telephony" | "voice_ai" | "payments"
    status: int | None = None
    detail: str = ""  # internal diagnostics only — never sent to customers
    retryable: bool = False
    extra: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return f"{self.service}:{self.kind} ({self.status}) {self.detail[:300]}"


def classify(status: int, body: str) -> str:
    text = body.lower()
    if status == 401:
        return AUTH
    if status == 403:
        return INSUFFICIENT_BALANCE if "balance" in text or "credit" in text else PERMISSION
    if status == 404:
        return NOT_FOUND
    if status in (400, 422):
        if "concurren" in text:
            return CONCURRENCY
        if "balance" in text or "insufficient" in text or "quota" in text:
            return INSUFFICIENT_BALANCE
        return VALIDATION
    if status == 402:
        return INSUFFICIENT_BALANCE
    if status == 429:
        return CONCURRENCY if "concurren" in text else RATE_LIMITED
    if status >= 500:
        return UNAVAILABLE
    return UNKNOWN


class HttpClient:
    """Synchronous client (used from API routes and Celery workers alike)."""

    # Tests inject an httpx.MockTransport here.
    transport: httpx.BaseTransport | None = None

    def __init__(self, service: str, base_url: str, *, headers: dict | None = None, auth=None,
                 timeout: float = 30.0, max_retries: int = 2):
        self.service, self.base_url, self.headers, self.auth = service, base_url.rstrip("/"), headers or {}, auth
        self.timeout, self.max_retries = timeout, max_retries

    def request(self, method: str, path: str, *, idempotent: bool | None = None, **kwargs) -> httpx.Response:
        idempotent = method in ("GET", "HEAD", "PUT", "DELETE") if idempotent is None else idempotent
        headers = {**self.headers, **kwargs.pop("headers", {})}
        if cid := correlation_id.get():
            headers.setdefault("X-Request-Id", cid)
        attempts = self.max_retries + 1 if idempotent else 1
        last: ProviderError | None = None
        for attempt in range(attempts):
            started = time.monotonic()
            try:
                with httpx.Client(base_url=self.base_url, timeout=self.timeout, auth=self.auth,
                                  transport=HttpClient.transport) as c:
                    r = c.request(method, path, headers=headers, **kwargs)
            except httpx.TimeoutException as e:
                last = ProviderError(NETWORK, self.service, None, f"timeout: {e}", retryable=True)
            except httpx.RequestError as e:
                last = ProviderError(NETWORK, self.service, None, f"network: {e}", retryable=True)
            else:
                elapsed = int((time.monotonic() - started) * 1000)
                log.info("%s %s %s -> %s in %sms", self.service, method, path, r.status_code, elapsed)
                if r.status_code < 400:
                    return r
                body = r.text[:2000]
                kind = classify(r.status_code, body)
                last = ProviderError(kind, self.service, r.status_code, scrub(body),
                                     retryable=kind in (RATE_LIMITED, UNAVAILABLE))
                if not last.retryable:
                    break
            if attempt + 1 < attempts:
                time.sleep(min(8.0, 0.5 * 2 ** attempt) + random.random() * 0.2)
        log.warning("%s %s %s failed: %s", self.service, method, path, last)
        raise last

    def json(self, method: str, path: str, **kwargs):
        r = self.request(method, path, **kwargs)
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            raise ProviderError(UNKNOWN, self.service, r.status_code, "non-JSON response")
