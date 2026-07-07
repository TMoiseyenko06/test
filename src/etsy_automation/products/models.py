"""Data structures describing a product to build and the built result."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ProductSpec:
    """The 'what to make' contract, distilled from a research Opportunity's
    gap analysis. This is what a generator consumes."""

    keyword: str
    title: str
    description: str
    tags: list[str]
    price: float
    image_prompt: str
    style: str = ""
    product_type: str = "wall_art"

    @classmethod
    def from_opportunity(cls, opp, defaults: dict) -> "ProductSpec":
        gap = opp.gap or {}
        price = float(gap.get("suggested_price") or defaults.get("price_min", 5.0))
        price = max(defaults.get("price_min", 3.5), min(price, defaults.get("price_max", 12.0)))
        tags = [t for t in (gap.get("tags") or []) if t][: defaults.get("tags_max", 13)]
        return cls(
            keyword=opp.keyword,
            title=(gap.get("seo_title") or opp.keyword.title())[:140],
            description=gap.get("description") or "",
            tags=tags,
            price=round(price, 2),
            image_prompt=gap.get("image_prompt") or opp.keyword,
            style=gap.get("style", ""),
            product_type=defaults.get("type", "wall_art"),
        )


@dataclass
class GeneratedProduct:
    """Everything produced for one product, ready to hand to the Etsy client."""

    spec: ProductSpec
    output_dir: Path
    hero_image: Path                       # the listing thumbnail / preview
    digital_files: list[Path] = field(default_factory=list)  # what the buyer downloads
    preview_images: list[Path] = field(default_factory=list) # additional listing images
    notes: str = ""
