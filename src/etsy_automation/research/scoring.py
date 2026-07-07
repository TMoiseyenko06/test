"""Turn raw market signals into a single 0-1 opportunity score.

The score rewards the shape of a good opportunity: real demand, but a thin or
low-engagement supply side (a gap), with enough price to be worth the effort.

Signals are normalized *across the current candidate set* (min-max), so the
score is relative — "which of these niches looks best right now" — not an
absolute market-size claim. Competition is inverted (fewer listings = higher
sub-score). Weights come from config so you can retune without touching code.
"""
from __future__ import annotations

import math

from .models import KeywordStats


def _minmax(values: list[float]) -> tuple[float, float]:
    lo, hi = min(values), max(values)
    return lo, hi


def _norm(value: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.5  # everything equal -> neutral
    return (value - lo) / (hi - lo)


def score_candidates(
    stats_list: list[KeywordStats],
    weights: dict[str, float],
) -> dict[str, float]:
    """Return {keyword: score 0-1}."""
    if not stats_list:
        return {}

    demands = [s.demand_index for s in stats_list]
    # log-compress listing counts: the difference between 200 and 2,000 matters
    # more than 200,000 vs 202,000. +1 avoids log(0).
    comps = [math.log1p(s.active_listings) for s in stats_list]
    prices = [s.avg_price for s in stats_list]
    engs = [s.avg_favorites for s in stats_list]

    d_lo, d_hi = _minmax(demands)
    c_lo, c_hi = _minmax(comps)
    p_lo, p_hi = _minmax(prices)
    e_lo, e_hi = _minmax(engs)

    w = weights
    scores: dict[str, float] = {}
    for s in stats_list:
        demand_n = _norm(s.demand_index, d_lo, d_hi)
        # invert competition: fewer listings -> higher sub-score
        competition_n = 1.0 - _norm(math.log1p(s.active_listings), c_lo, c_hi)
        price_n = _norm(s.avg_price, p_lo, p_hi)
        engagement_n = _norm(s.avg_favorites, e_lo, e_hi)

        score = (
            w.get("demand", 0.4) * demand_n
            + w.get("competition", 0.3) * competition_n
            + w.get("price", 0.15) * price_n
            + w.get("engagement", 0.15) * engagement_n
        )
        scores[s.keyword] = round(score, 4)
    return scores
