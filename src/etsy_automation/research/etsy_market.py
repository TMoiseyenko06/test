"""Competition signals from Etsy's official Open API v3.

Etsy does NOT expose search volume / demand. What it *does* give us for a
keyword is the pool of currently-active listings, from which we derive:

  * active_listings  -> saturation (how crowded the niche is)
  * avg_price        -> how much money is on the table per sale
  * avg_favorites    -> buyer engagement with existing products

`findAllListingsActive` (GET /application/listings/active) accepts a
`keywords` filter and returns a `count` plus a page of results. That single
call gives us everything above. It only needs the app's x-api-key (no OAuth),
so competition research works before your listing write-access is approved.

If no API key is configured, callers should fall back to the mock provider.
"""
from __future__ import annotations

import statistics

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .models import KeywordStats

BASE_URL = "https://openapi.etsy.com/v3/application"


class EtsyMarket:
    def __init__(self, api_key: str, timeout: int = 30) -> None:
        if not api_key:
            raise ValueError("Etsy API key required for market research.")
        self.api_key = api_key
        self.timeout = timeout

    @retry(
        retry=retry_if_exception_type(requests.RequestException),
        wait=wait_exponential(multiplier=2, min=2, max=16),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _get(self, path: str, params: dict) -> dict:
        resp = requests.get(
            f"{BASE_URL}{path}",
            headers={"x-api-key": self.api_key},
            params=params,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def keyword_stats(self, keyword: str, sample_size: int = 100) -> KeywordStats:
        """Fetch competition stats for a single keyword."""
        # limit is capped at 100 per page by Etsy.
        data = self._get(
            "/listings/active",
            {
                "keywords": keyword,
                "limit": min(sample_size, 100),
                "sort_on": "score",           # Etsy "relevancy" ordering
            },
        )
        results = data.get("results", [])
        count = int(data.get("count", len(results)))

        prices, favorites = [], []
        for listing in results:
            price = _extract_price(listing)
            if price is not None:
                prices.append(price)
            favorites.append(int(listing.get("num_favorers", 0) or 0))

        return KeywordStats(
            keyword=keyword,
            active_listings=count,
            avg_price=round(statistics.mean(prices), 2) if prices else 0.0,
            avg_favorites=round(statistics.mean(favorites), 2) if favorites else 0.0,
            sample_size=len(results),
            source="etsy",
        )


def _extract_price(listing: dict) -> float | None:
    """Etsy v3 returns price as {amount, divisor, currency_code}."""
    price = listing.get("price")
    if isinstance(price, dict) and price.get("amount") is not None:
        divisor = price.get("divisor") or 100
        return round(price["amount"] / divisor, 2)
    # older/simple shapes
    if isinstance(price, (int, float)):
        return float(price)
    return None
