"""Payment adapter. Provider names, IDs, URLs and payload shapes stay inside this module."""
import html
import hashlib
import hmac
import json
from decimal import Decimal
from typing import Any

from app.integrations.base import HttpClient, NOT_CONFIGURED, ProviderError
from app.core.config import settings

BASE_URL = "https://api.razorpay.com"
CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js"


def payments_enabled() -> bool:
    return bool(settings.payments_key_id and settings.payments_key_secret)


def _client() -> HttpClient:
    if not payments_enabled():
        raise ProviderError(NOT_CONFIGURED, "payments", detail="payment credentials are not configured")
    return HttpClient("payments", BASE_URL, auth=(settings.payments_key_id, settings.payments_key_secret))


def to_minor(amount: Decimal) -> int:
    return int((amount * 100).quantize(Decimal("1")))


def create_plan(*, name: str, amount: Decimal, currency: str, period: str, version: int) -> str:
    data = _client().json("POST", "/v1/plans", json={
        "period": period, "interval": 1,
        "item": {"name": f"{name} plan", "amount": to_minor(amount), "currency": currency,
                 "description": f"Auralink {name} {period} subscription"},
        "notes": {"product": "Auralink", "plan_version": str(version)},
    }, idempotent=False)
    if not data.get("id"):
        raise ProviderError("unknown", "payments", detail="plan creation returned no id")
    return data["id"]


def create_subscription(*, plan_ref: str, start_at: int | None, workspace_id: str,
                        local_subscription_id: str, total_count: int) -> dict:
    body: dict[str, Any] = {"plan_id": plan_ref, "total_count": total_count, "customer_notify": True,
                            "notes": {"workspace_id": workspace_id, "local_subscription_id": local_subscription_id}}
    if start_at:
        body["start_at"] = start_at
    data = _client().json("POST", "/v1/subscriptions", json=body, idempotent=False)
    if not data.get("id"):
        raise ProviderError("unknown", "payments", detail="subscription creation returned no id")
    return data


def cancel_subscription(subscription_ref: str, *, at_cycle_end: bool = True) -> dict:
    return _client().json("POST", f"/v1/subscriptions/{subscription_ref}/cancel",
                          json={"cancel_at_cycle_end": at_cycle_end}, idempotent=False)


def get_subscription(subscription_ref: str) -> dict:
    return _client().json("GET", f"/v1/subscriptions/{subscription_ref}")


def create_order(*, amount: Decimal, currency: str, receipt: str, notes: dict[str, str]) -> str:
    data = _client().json("POST", "/v1/orders", json={"amount": to_minor(amount), "currency": currency,
                                                         "receipt": receipt[:40], "notes": notes}, idempotent=False)
    if not data.get("id"):
        raise ProviderError("unknown", "payments", detail="order creation returned no id")
    return data["id"]


def get_payment(payment_ref: str) -> dict:
    return _client().json("GET", f"/v1/payments/{payment_ref}")


def create_refund(payment_ref: str, *, amount: Decimal, receipt: str, reason: str | None) -> dict:
    return _client().json("POST", f"/v1/payments/{payment_ref}/refund",
                          json={"amount": to_minor(amount), "receipt": receipt[:40],
                                "notes": {"reason": (reason or "")[:200]}}, idempotent=False)


def verify_checkout_signature(remote_ref: str, payment_ref: str, signature: str | None) -> bool:
    if not settings.payments_key_secret or not signature:
        return False
    expected = hmac.new(settings.payments_key_secret.encode(), f"{remote_ref}|{payment_ref}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def checkout_html(*, options: dict, session_token: str, nonce: str, return_url: str) -> str:
    """Render the hosted checkout bridge. Values are never returned from the JSON API."""
    encoded = json.dumps(options, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e")
    token = json.dumps(session_token).replace("<", "\\u003c")
    safe_return = json.dumps(return_url).replace("<", "\\u003c")
    safe_nonce = html.escape(nonce, quote=True)
    script_url = html.escape(CHECKOUT_JS, quote=True)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Auralink secure checkout</title>
    <style>body{{font:16px system-ui,sans-serif;color:#172033;margin:0;display:grid;min-height:100vh;place-items:center;background:#f8fafc}}main{{max-width:440px;padding:32px;text-align:center;background:white;border:1px solid #e2e8f0;border-radius:18px}}button{{background:#4f46e5;color:white;border:0;border-radius:10px;padding:12px 18px;font:inherit;cursor:pointer}}p{{color:#64748b}}#message{{margin-top:18px}}</style></head><body><main><h1>Secure billing</h1><p>Complete payment to update your Auralink plan.</p><button id="open">Continue to checkout</button><p id="message" aria-live="polite"></p></main>
    <script nonce="{safe_nonce}" src="{script_url}"></script><script nonce="{safe_nonce}">
    const config={encoded}; const token={token}; const returnUrl={safe_return}; const button=document.getElementById('open'); const message=document.getElementById('message');
    config.handler=async function(r){{const payload={{token:token,payment_id:r.razorpay_payment_id,signature:r.razorpay_signature,
      order_id:r.razorpay_order_id||null,subscription_id:r.razorpay_subscription_id||null}};
      try{{const res=await fetch('/api/v1/billing/checkout/confirm',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
        if(!res.ok)throw new Error();message.textContent='Payment received. Your billing status will update after confirmation.';button.textContent='Return to billing';button.onclick=()=>location.assign(returnUrl);}}
      catch{{message.textContent='Payment confirmation is still processing. Return to billing to check the latest status.';}}}};
    const checkout=new Razorpay(config); checkout.on('payment.failed',()=>{{message.textContent='Payment was not completed. You can return and try again.';}});
    button.onclick=()=>checkout.open(); checkout.open();
    </script></body></html>"""


def verify_webhook_signature(raw_body: bytes, signature: str | None, secret: str | None = None) -> bool:
    """Gateway webhooks are signed with HMAC-SHA256 (hex) of the raw request body using the webhook secret."""
    secret = secret if secret is not None else settings.payments_webhook_secret
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
