"""Plain data structures that flow through the research pipeline.

Kept dependency-free (stdlib dataclasses) so they can be serialized to JSON,
logged, cached, or handed to the LLM without dragging in the network layer.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class NicheCandidate:
    """A concrete long-tail niche the LLM proposed from a seed keyword."""

    keyword: str                # e.g. "boho nursery printable wall art set"
    seed: str                   # which seed keyword it was expanded from
    rationale: str = ""         # why the LLM thinks this could be an opportunity


@dataclass
class KeywordStats:
    """Market signals gathered for one keyword."""

    keyword: str
    demand_index: float = 0.0        # 0-100 Google Trends interest (demand proxy)
    active_listings: int = 0         # Etsy competition (how many exist)
    avg_price: float = 0.0           # avg listing price in shop currency
    avg_favorites: float = 0.0       # engagement signal (favorites per listing)
    sample_size: int = 0             # how many listings we actually sampled
    source: str = "unknown"          # "etsy+trends" | "mock" | ...


@dataclass
class Opportunity:
    """A scored, ranked niche opportunity — the output of research."""

    keyword: str
    seed: str
    score: float                     # 0-1 composite opportunity score
    stats: KeywordStats
    rationale: str = ""              # LLM rationale from candidate stage
    gap: dict = field(default_factory=dict)   # LLM gap analysis (filled later)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d
