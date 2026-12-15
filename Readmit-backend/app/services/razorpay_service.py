import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request

from fastapi import HTTPException, status

from app.core.config import settings

RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


def has_razorpay_api_keys() -> bool:
    return bool(settings.razorpay_key_id.strip() and settings.razorpay_key_secret.strip())


def _require_razorpay_keys() -> tuple[str, str]:
    key_id = settings.razorpay_key_id.strip()
    key_secret = settings.razorpay_key_secret.strip()
    if not key_id or not key_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Razorpay credentials (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured "
                "in the backend environment."
            ),
        )
    return key_id, key_secret


def _razorpay_request(method: str, path: str, payload: dict | None = None) -> dict:
    key_id, key_secret = _require_razorpay_keys()
    auth_token = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{RAZORPAY_API_BASE}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Basic {auth_token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Razorpay gateway error ({exc.code}): {raw[:200]}",
        ) from exc
    except urllib.error.URLError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not reach Razorpay payment gateway.",
        ) from exc


def create_razorpay_order(
    amount_paise: int,
    receipt: str,
    notes: dict | None = None,
) -> dict:
    if amount_paise <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be greater than zero.",
        )
    payload = {
        "amount": int(amount_paise),
        "currency": "INR",
        "receipt": receipt[:40],
        "payment_capture": 1,
        "notes": notes or {},
    }
    return _razorpay_request("POST", "/orders", payload)


def fetch_razorpay_payment(razorpay_payment_id: str) -> dict:
    return _razorpay_request("GET", f"/payments/{razorpay_payment_id}")


def refund_razorpay_payment(
    razorpay_payment_id: str,
    amount_paise: int,
    notes: dict | None = None,
) -> dict:
    return _razorpay_request(
        "POST",
        f"/payments/{razorpay_payment_id}/refund",
        {"amount": int(amount_paise), "notes": notes or {}},
    )


def verify_checkout_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    _, key_secret = _require_razorpay_keys()
    body = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature.strip())


def create_razorpay_payment_link(
    amount_paise: int,
    reference_id: str,
    description: str,
    callback_url: str,
) -> dict:
    if amount_paise <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be greater than zero.",
        )
    payload = {
        "amount": int(amount_paise),
        "currency": "INR",
        "reference_id": reference_id[:40],
        "description": description[:255],
        "callback_url": callback_url,
        "callback_method": "get",
    }
    return _razorpay_request("POST", "/payment_links", payload)


def fetch_razorpay_payment_link(payment_link_id: str) -> dict:
    return _razorpay_request("GET", f"/payment_links/{payment_link_id}")


def verify_payment_link_signature(
    payment_link_id: str,
    payment_link_reference_id: str,
    payment_link_status: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    _, key_secret = _require_razorpay_keys()
    body = (
        f"{payment_link_id}|{payment_link_reference_id}|"
        f"{payment_link_status}|{razorpay_payment_id}"
    ).encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature.strip())


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    secret = settings.razorpay_webhook_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAZORPAY_WEBHOOK_SECRET is not configured.",
        )
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())
