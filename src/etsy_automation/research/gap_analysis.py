"""LLM-driven niche expansion and gap analysis.

Two LLM steps live here:

  expand_niches()  -> take broad seed keywords and brainstorm concrete,
                      buyable long-tail niches worth evaluating.
  analyze_gap()    -> given a scored opportunity + what the current listings
                      look like, articulate the specific PRODUCT GAP and a
                      concrete product concept to fill it.

Both return structured JSON so the rest of the pipeline stays deterministic.
The mock fallbacks let the whole thing run offline with --dry-run.
"""
from __future__ import annotations

from ..llm import OpenRouterClient
from .models import NicheCandidate, Opportunity

_EXPAND_SYSTEM = (
    "You are an Etsy market analyst specializing in DIGITAL products "
    "(printables, templates, wall art, planners, SVGs). You find specific, "
    "buyable long-tail niches, not vague categories."
)

_GAP_SYSTEM = (
    "You are a product strategist for an Etsy digital-goods shop. You identify "
    "the precise gap in a niche's current offerings and propose one concrete "
    "product that would stand out and sell."
)


def expand_niches(
    client: OpenRouterClient,
    seed_keywords: list[str],
    per_seed: int = 5,
) -> list[NicheCandidate]:
    """Expand each seed keyword into concrete long-tail niche candidates."""
    prompt = (
        f"For each of these seed keywords, propose {per_seed} SPECIFIC long-tail "
        f"digital-product niches on Etsy that a buyer would actually search for.\n"
        f"Seed keywords: {seed_keywords}\n\n"
        "Favor niches with clear demand but that feel under-served or generic in "
        "today's market. Return a JSON array of objects with keys: "
        '"keyword" (the searchable long-tail phrase), "seed" (which seed it came '
        'from), "rationale" (one sentence on why it may be an opportunity).'
    )
    data = client.chat_json(prompt, system=_EXPAND_SYSTEM, max_tokens=3000)
    candidates: list[NicheCandidate] = []
    for item in data if isinstance(data, list) else []:
        try:
            candidates.append(
                NicheCandidate(
                    keyword=str(item["keyword"]).strip(),
                    seed=str(item.get("seed", "")).strip(),
                    rationale=str(item.get("rationale", "")).strip(),
                )
            )
        except (KeyError, TypeError):
            continue
    return candidates


def analyze_gap(client: OpenRouterClient, opp: Opportunity) -> dict:
    """Given a scored opportunity, produce a concrete product concept.

    Returns a dict with the gap, the proposed product, style direction, target
    price, SEO title, tags, and an image-generation prompt the generator can
    use directly.
    """
    s = opp.stats
    prompt = (
        f"Niche keyword: {opp.keyword}\n"
        f"Market signals: demand_index={s.demand_index}/100, "
        f"active_listings={s.active_listings}, avg_price=${s.avg_price}, "
        f"avg_favorites={s.avg_favorites}.\n"
        f"Analyst note: {opp.rationale}\n\n"
        "Identify the specific GAP in the current products for this niche and "
        "propose ONE concrete digital product to fill it. Return JSON with keys:\n"
        '  "gap": one-paragraph description of what buyers want but current '
        "listings under-deliver;\n"
        '  "product_concept": what exactly to make;\n'
        '  "style": visual/aesthetic direction (colors, mood, motifs);\n'
        '  "suggested_price": number (USD);\n'
        '  "seo_title": <=140 char Etsy title, keyword-rich, human-readable;\n'
        '  "description": 2-3 paragraph Etsy listing description;\n'
        '  "tags": array of up to 13 Etsy tags (each <=20 chars);\n'
        '  "image_prompt": a detailed prompt for an image model to render the '
        "hero design (describe subject, composition, palette, style; no text "
        "overlays unless essential)."
    )
    data = client.chat_json(prompt, system=_GAP_SYSTEM, max_tokens=2500)
    return data if isinstance(data, dict) else {}


# --------------------------------------------------------------------------
# Offline mock fallbacks (used by --dry-run so the pipeline runs with no key)
# --------------------------------------------------------------------------
def mock_expand(seed_keywords: list[str], per_seed: int = 3) -> list[NicheCandidate]:
    modifiers = ["minimalist", "boho", "vintage-inspired", "kawaii", "mid-century"]
    out: list[NicheCandidate] = []
    for seed in seed_keywords:
        for i in range(per_seed):
            mod = modifiers[i % len(modifiers)]
            out.append(
                NicheCandidate(
                    keyword=f"{mod} {seed}",
                    seed=seed,
                    rationale=f"[mock] {mod} styling appears under-served for '{seed}'.",
                )
            )
    return out


def mock_gap(opp: Opportunity) -> dict:
    return {
        "gap": f"[mock] Listings for '{opp.keyword}' are generic; buyers want a "
        "cohesive, well-designed set rather than one-off files.",
        "product_concept": f"A curated bundle for '{opp.keyword}'.",
        "style": "clean, modern, muted earthy palette",
        "suggested_price": 6.5,
        "seo_title": f"{opp.keyword.title()} | Instant Download Printable Set",
        "description": (
            f"A polished digital set for {opp.keyword}. Instant download, "
            "print at home or at a print shop. Personal use.\n\n"
            "[mock description generated in --dry-run mode]"
        ),
        "tags": (opp.keyword.split() + ["printable", "digital download", "wall art"])[:13],
        "image_prompt": (
            f"High-resolution {opp.keyword}, clean modern composition, muted "
            "earthy palette, gallery-quality print design, no text"
        ),
    }
