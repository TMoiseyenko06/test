"""Demand proxy via Google Trends (pytrends).

Etsy gives us competition but not demand, so we approximate relative demand
with Google Trends search interest. It's a proxy, not gospel: it measures
Google searches, not Etsy searches, and Trends normalizes 0-100 within each
request. We batch keywords (max 5 per Trends request) and read the mean
interest over the last 12 months as `demand_index`.

Trends has no official API and rate-limits aggressively; pytrends can raise.
Callers should treat a demand of 0 / an exception as "unknown" and lean on
the other signals rather than crashing the run.
"""
from __future__ import annotations

import time

try:
    from pytrends.request import TrendReq
    _PYTRENDS_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency / import-time issues
    _PYTRENDS_AVAILABLE = False


class DemandProvider:
    def __init__(self, timeframe: str = "today 12-m", geo: str = "US") -> None:
        self.timeframe = timeframe
        self.geo = geo
        self._client = TrendReq(hl="en-US", tz=360) if _PYTRENDS_AVAILABLE else None

    @property
    def available(self) -> bool:
        return self._client is not None

    def demand_for(self, keywords: list[str]) -> dict[str, float]:
        """Return {keyword: demand_index 0-100}. Missing/failed keywords map
        to 0.0 so the caller can still score them on the other signals."""
        result: dict[str, float] = {kw: 0.0 for kw in keywords}
        if not self.available:
            return result

        # Trends allows max 5 terms per payload.
        for batch in _chunk(keywords, 5):
            try:
                self._client.build_payload(batch, timeframe=self.timeframe, geo=self.geo)
                frame = self._client.interest_over_time()
            except Exception:
                # rate limited / no data — skip this batch, keep zeros
                time.sleep(2)
                continue
            if frame is None or frame.empty:
                continue
            for kw in batch:
                if kw in frame.columns:
                    result[kw] = round(float(frame[kw].mean()), 2)
            time.sleep(1)  # be polite to Trends
        return result


def _chunk(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]
