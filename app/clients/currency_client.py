"""External currency exchange API adapter with TTL caching.

Uses the free ExchangeRate-API open endpoint (no key required):
    https://open.er-api.com/v6/latest/{base}

Every external call enforces a strict timeout and maps upstream failures to
clean HTTP errors: 404 unsupported currency, 504 timeout, 502 other errors.
"""

import time

import requests
from fastapi import HTTPException

from app.config import settings

EXCHANGE_RATE_URL = "https://open.er-api.com/v6/latest"

# In-memory TTL cache: base currency -> (saved_at_epoch, full API payload)
_cache: dict[str, tuple[float, dict]] = {}


def _fetch_rates_table(base_currency: str) -> dict:
    """Fetch (or reuse from cache) the full rates table for a base currency."""
    entry = _cache.get(base_currency)
    if entry is not None and time.time() - entry[0] <= settings.cache_ttl_seconds:
        return entry[1]

    try:
        resp = requests.get(
            f"{EXCHANGE_RATE_URL}/{base_currency}",
            timeout=settings.http_timeout_seconds,
        )
        if resp.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Currency '{base_currency}' is not supported.",
            )
        resp.raise_for_status()
        data = resp.json()
    except requests.Timeout:
        raise HTTPException(
            status_code=504, detail="Upstream exchange-rate service timed out."
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Exchange-rate API error: {exc}")

    if data.get("result") != "success":
        raise HTTPException(
            status_code=404,
            detail=f"Currency '{base_currency}' is not supported.",
        )

    _cache[base_currency] = (time.time(), data)
    return data


def fetch_rate(base_currency: str, target_currency: str) -> dict:
    """Return the live exchange rate from base_currency to target_currency."""
    base_currency = base_currency.upper()
    target_currency = target_currency.upper()

    if base_currency == target_currency:
        return {
            "base_currency": base_currency,
            "target_currency": target_currency,
            "rate": 1.0,
            "last_updated": None,
        }

    data = _fetch_rates_table(base_currency)
    rates = data.get("rates", {})
    if target_currency not in rates:
        raise HTTPException(
            status_code=404,
            detail=f"Currency '{target_currency}' is not supported.",
        )

    return {
        "base_currency": base_currency,
        "target_currency": target_currency,
        "rate": float(rates[target_currency]),
        "last_updated": data.get("time_last_update_utc"),
    }
