import time
from decimal import Decimal

import httpx

FRANKFURTER_URL = "https://api.frankfurter.dev/v2/rate/{base}/{quote}"
CACHE_TTL_SECONDS = 600  # 10 minutes

# (base, quote) -> (rate, timestamp)
_rate_cache: dict[tuple[str, str], tuple[Decimal, float]] = {}

# Approximate fallback rates used only if the live API is down and cache is empty
FALLBACK_RATES: dict[tuple[str, str], Decimal] = {
    ("ZAR", "USD"): Decimal("0.055"),
    ("USD", "ZAR"): Decimal("18.18"),
    ("ZAR", "EUR"): Decimal("0.051"),
    ("EUR", "ZAR"): Decimal("19.60"),
    ("USD", "EUR"): Decimal("0.92"),
    ("EUR", "USD"): Decimal("1.09"),
}


def get_fx_rate(base: str, quote: str) -> tuple[Decimal, str]:
    base = base.upper()
    quote = quote.upper()

    if base == quote:
        return Decimal("1"), "same_currency"

    pair = (base, quote)
    now = time.monotonic()

    cached = _rate_cache.get(pair)
    if cached and (now - cached[1]) < CACHE_TTL_SECONDS:
        return cached[0], "cache"

    url = FRANKFURTER_URL.format(base=base.lower(), quote=quote.lower())
    try:
        response = httpx.get(url, timeout=5.0)
        response.raise_for_status()
        data = response.json()
        rate = Decimal(str(data["rate"]))
        _rate_cache[pair] = (rate, now)
        return rate, "live_frankfurter"
    except (httpx.HTTPError, KeyError, ValueError):
        if cached:
            return cached[0], "stale_cache"
        if pair in FALLBACK_RATES:
            return FALLBACK_RATES[pair], "static_fallback"
        raise ValueError(f"Unsupported currency pair: {base}/{quote}")