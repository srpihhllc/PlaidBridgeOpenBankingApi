# =============================================================================
# FILE: app/services/card_manager.py
# DESCRIPTION: Unified Treasury Prime client & card management service
#              (sandbox & production) using HTTP Basic Auth & idempotency.
# =============================================================================

from __future__ import annotations

import base64
import logging
import os
import uuid
from typing import Any, Final

import requests
from requests import RequestException, Response

logger = logging.getLogger(__name__)

SANDBOX_DEFAULT_URL: Final[str] = "https://api.sandbox.treasuryprime.com"
PROD_DEFAULT_URL: Final[str] = "https://api.treasuryprime.com"
REQUEST_TIMEOUT: Final[int] = 15


def get_treasury_prime_config() -> tuple[str, str]:
    """Resolve (base_url, api_key) from TREASURY_PRIME_ENV."""
    env = os.getenv("TREASURY_PRIME_ENV", "sandbox").strip().lower()
    if env == "production":
        base_url = os.getenv(
            "TREASURY_PRIME_PRODUCTION_API_URL", PROD_DEFAULT_URL
        ).rstrip("/")
        api_key = (
            os.getenv("TREASURY_PRIME_PRODUCTION_API_KEY")
            or os.getenv("TREASURY_PRIME_API_KEY", "")
        ).strip()
    else:
        base_url = os.getenv(
            "TREASURY_PRIME_SANDBOX_API_URL", SANDBOX_DEFAULT_URL
        ).rstrip("/")
        api_key = (
            os.getenv("TREASURY_PRIME_SANDBOX_API_KEY")
            or os.getenv("TREASURY_PRIME_API_KEY", "")
        ).strip()
    return base_url, api_key


def _auth_headers(idempotency_key: str | None = None) -> dict[str, str]:
    """Return HTTP Basic Auth and JSON headers for Treasury Prime."""
    _, api_key = get_treasury_prime_config()
    headers: dict[str, str] = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "PlaidBridgeOpenBankingApi/1.0",
    }
    if api_key:
        token = base64.b64encode(api_key.encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"
    if idempotency_key:
        headers["X-Idempotency-Key"] = idempotency_key
    return headers


def tp_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> Response:
    """Send an authenticated request to the active Treasury Prime env."""
    base_url, api_key = get_treasury_prime_config()
    if not api_key or ":" not in api_key:
        raise RuntimeError(
            "Treasury Prime key must be configured as KEY_ID:SECRET_KEY"
        )
    clean_path = path if path.startswith("/") else f"/{path}"
    upper_method = method.upper()
    idem = idempotency_key
    if idem is None and upper_method in {"POST", "PUT", "PATCH"}:
        idem = str(uuid.uuid4())
    return requests.request(
        method=upper_method,
        url=f"{base_url}{clean_path}",
        headers=_auth_headers(idempotency_key=idem),
        json=payload,
        params=params,
        timeout=REQUEST_TIMEOUT,
    )


def list_accounts(status: str | None = None) -> list[dict[str, Any]]:
    """Fetch Treasury Prime ledger accounts for the active environment."""
    params = {"status": status} if status else None
    res = tp_request("GET", "/account", params=params)
    res.raise_for_status()
    return res.json().get("data", [])


def create_book_transfer(
    from_account_id: str,
    to_account_id: str,
    amount: str,
    userdata: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Execute an internal book transfer between Treasury Prime accounts."""
    body: dict[str, Any] = {
        "from_account_id": from_account_id,
        "to_account_id": to_account_id,
        "amount": amount,
    }
    if userdata:
        body["userdata"] = userdata
    res = tp_request(
        "POST", "/book", payload=body, idempotency_key=idempotency_key
    )
    res.raise_for_status()
    return res.json()


def suspend_card(card_id: str) -> bool:
    """Suspend a card in Treasury Prime."""
    base_url, _ = get_treasury_prime_config()
    url = f"{base_url}/cards/{card_id}/suspend"
    headers = _auth_headers(idempotency_key=str(uuid.uuid4()))
    try:
        res: Response = requests.post(
            url, headers=headers, timeout=REQUEST_TIMEOUT
        )
        return res.status_code == 200
    except RequestException as e:
        logger.error(f"Network error suspending card {card_id}: {e}")
        return False


def unfreeze_card(card_id: str) -> bool:
    """Unfreeze (unsuspend) a card in Treasury Prime."""
    base_url, _ = get_treasury_prime_config()
    url = f"{base_url}/cards/{card_id}/unsuspend"
    headers = _auth_headers(idempotency_key=str(uuid.uuid4()))
    try:
        res: Response = requests.post(
            url, headers=headers, timeout=REQUEST_TIMEOUT
        )
        return res.status_code == 200
    except RequestException as e:
        logger.error(f"Network error unfreezing card {card_id}: {e}")
        return False


__all__ = [
    "create_book_transfer",
    "get_treasury_prime_config",
    "list_accounts",
    "suspend_card",
    "tp_request",
    "unfreeze_card",
]
