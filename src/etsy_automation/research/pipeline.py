"""Research pipeline: seed keywords -> ranked, gap-analyzed opportunities.

Flow:
    1. expand   seeds into concrete long-tail niches         (LLM)
    2. measure  demand (Google Trends) + competition (Etsy)  (network)
    3. score    each niche into a 0-1 opportunity score      (local math)
    4. filter   to those clearing the config threshold
    5. explain  the product gap for the top N                (LLM)

Everything degrades gracefully: with --dry-run (or missing keys) it uses mock
providers so you can see the full pipeline shape before spending a cent.
"""
from __future__ import annotations

import hashlib
import random

from ..config import Config
from ..llm import OpenRouterClient
from . import gap_analysis
from .demand import DemandProvider
from .etsy_market import EtsyMarket
from .models import KeywordStats, NicheCandidate, Opportunity
from .scoring import score_candidates


def discover_opportunities(
    config: Config,
    *,
    dry_run: bool = False,
    top_n: int = 5,
    per_seed: int = 5,
    log=print,
) -> list[Opportunity]:
    use_llm = config.secrets.has_openrouter and not dry_run
    use_etsy = bool(config.secrets.etsy_api_key) and not dry_run

    client = (
        OpenRouterClient(
            api_key=config.secrets.openrouter_api_key,
            llm_model=config.secrets.openrouter_llm_model,
            image_model=config.secrets.openrouter_image_model,
            app_url=config.secrets.openrouter_app_url,
            app_title=config.secrets.openrouter_app_title,
        )
        if use_llm
        else None
    )

    # 1. expand seeds -> candidates
    seeds = config.seed_keywords
    if client:
        log(f"Expanding {len(seeds)} seed keywords via {config.secrets.openrouter_llm_model}...")
        candidates = gap_analysis.expand_niches(client, seeds, per_seed=per_seed)
    else:
        log("[dry-run] Expanding seed keywords with mock provider...")
        candidates = gap_analysis.mock_expand(seeds, per_seed=per_seed)

    max_candidates = int(config.research.get("max_candidates", 40))
    candidates = candidates[:max_candidates]
    log(f"  -> {len(candidates)} candidate niches")

    # 2. gather signals
    stats_by_kw = _gather_signals(config, candidates, use_etsy=use_etsy, log=log)

    # 3. score
    scores = score_candidates(list(stats_by_kw.values()), config.scoring_weights)

    opportunities: list[Opportunity] = []
    for cand in candidates:
        stats = stats_by_kw.get(cand.keyword)
        if stats is None:
            continue
        opportunities.append(
            Opportunity(
                keyword=cand.keyword,
                seed=cand.seed,
                score=scores.get(cand.keyword, 0.0),
                stats=stats,
                rationale=cand.rationale,
            )
        )

    # 4. filter + rank
    threshold = float(config.research.get("min_opportunity_score", 0.55))
    opportunities.sort(key=lambda o: o.score, reverse=True)
    surviving = [o for o in opportunities if o.score >= threshold]
    log(f"{len(surviving)}/{len(opportunities)} niches clear the {threshold} opportunity bar")

    # 5. gap analysis for the top N (the expensive LLM step, so limit it)
    top = (surviving or opportunities)[:top_n]
    for opp in top:
        if client:
            log(f"  analyzing gap: {opp.keyword}")
            opp.gap = gap_analysis.analyze_gap(client, opp)
        else:
            opp.gap = gap_analysis.mock_gap(opp)

    return top


def _gather_signals(
    config: Config,
    candidates: list[NicheCandidate],
    *,
    use_etsy: bool,
    log=print,
) -> dict[str, KeywordStats]:
    keywords = [c.keyword for c in candidates]

    # demand (Google Trends) — best-effort, never fatal
    demand_map: dict[str, float] = {kw: 0.0 for kw in keywords}
    if not use_etsy:
        log("[dry-run] Using mock demand + competition signals...")
        return {kw: _mock_stats(kw) for kw in keywords}

    try:
        provider = DemandProvider()
        if provider.available:
            log("Querying Google Trends for demand signals...")
            demand_map = provider.demand_for(keywords)
        else:
            log("  pytrends unavailable; demand signal defaulting to 0.")
    except Exception as exc:  # pragma: no cover
        log(f"  demand lookup failed ({exc}); continuing without it.")

    # competition (Etsy API)
    market = EtsyMarket(config.secrets.etsy_api_key)
    sample = int(config.research.get("etsy_sample_size", 100))
    stats: dict[str, KeywordStats] = {}
    log(f"Querying Etsy active listings for {len(keywords)} keywords...")
    for kw in keywords:
        try:
            ks = market.keyword_stats(kw, sample_size=sample)
        except Exception as exc:
            log(f"  etsy lookup failed for '{kw}' ({exc}); skipping.")
            continue
        ks.demand_index = demand_map.get(kw, 0.0)
        ks.source = "etsy+trends"
        stats[kw] = ks
    return stats


def _mock_stats(keyword: str) -> KeywordStats:
    """Deterministic pseudo-random stats seeded by the keyword, so dry-run
    output is stable across runs but still varies between niches."""
    seed = int(hashlib.md5(keyword.encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)
    return KeywordStats(
        keyword=keyword,
        demand_index=round(rng.uniform(20, 95), 1),
        active_listings=rng.randint(150, 25000),
        avg_price=round(rng.uniform(3.0, 18.0), 2),
        avg_favorites=round(rng.uniform(5, 400), 1),
        sample_size=100,
        source="mock",
    )
