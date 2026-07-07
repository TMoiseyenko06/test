"""Central configuration: merges environment secrets (.env) with tunable
YAML knobs (config.yaml) into one object the rest of the app reads from.

Nothing here talks to the network. Import `load_config()` and pass the
result around; that keeps the modules testable and free of global state.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Repo root = two levels up from this file (src/etsy_automation/config.py).
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"


@dataclass
class Secrets:
    """Everything sensitive, sourced from environment / .env."""

    openrouter_api_key: str = ""
    openrouter_llm_model: str = "anthropic/claude-sonnet-5"
    openrouter_image_model: str = "google/gemini-2.5-flash-image"
    openrouter_app_url: str = ""
    openrouter_app_title: str = "Etsy Niche Automation"

    etsy_api_key: str = ""
    etsy_api_secret: str = ""
    etsy_shop_id: str = ""
    etsy_oauth_redirect: str = "http://localhost:3003/callback"
    etsy_access_token: str = ""
    etsy_refresh_token: str = ""
    etsy_publish_mode: str = "draft"

    @property
    def has_openrouter(self) -> bool:
        return bool(self.openrouter_api_key)

    @property
    def has_etsy(self) -> bool:
        return bool(self.etsy_api_key and self.etsy_access_token and self.etsy_shop_id)


@dataclass
class Config:
    secrets: Secrets
    research: dict[str, Any] = field(default_factory=dict)
    products: dict[str, Any] = field(default_factory=dict)
    etsy: dict[str, Any] = field(default_factory=dict)

    # Convenience typed accessors for the most-used knobs, with defaults so a
    # missing config.yaml still yields a working pipeline.
    @property
    def seed_keywords(self) -> list[str]:
        return self.research.get("seed_keywords", ["digital planner", "printable wall art"])

    @property
    def scoring_weights(self) -> dict[str, float]:
        return self.research.get(
            "scoring_weights",
            {"demand": 0.4, "competition": 0.3, "price": 0.15, "engagement": 0.15},
        )


_DEFAULT_YAML = {
    "research": {
        "seed_keywords": ["digital planner", "printable wall art", "resume template"],
        "max_candidates": 40,
        "etsy_sample_size": 100,
        "scoring_weights": {"demand": 0.4, "competition": 0.3, "price": 0.15, "engagement": 0.15},
        "min_opportunity_score": 0.55,
    },
    "products": {
        "type": "wall_art",
        "wall_art_sizes": [[24, 36], [16, 24], [12, 18], [8, 12]],
        "image_model_size": "1024x1536",
        "bundle_format": "zip",
    },
    "etsy": {
        "quantity": 999,
        "who_made": "i_did",
        "when_made": "made_to_order",
        "is_supply": False,
        "taxonomy_id": 2078,
        "currency": "USD",
        "price_min": 3.5,
        "price_max": 12.0,
        "tags_max": 13,
    },
}


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _DEFAULT_YAML
    with path.open() as fh:
        loaded = yaml.safe_load(fh) or {}
    # shallow-merge each top-level section over defaults so partial configs work
    merged: dict[str, Any] = {}
    for section, defaults in _DEFAULT_YAML.items():
        merged[section] = {**defaults, **(loaded.get(section) or {})}
    return merged


def load_config(config_path: str | Path | None = None) -> Config:
    """Load .env + config.yaml (falling back to config.example.yaml, then
    built-in defaults) into a single Config object."""
    load_dotenv(ROOT / ".env")

    secrets = Secrets(
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
        openrouter_llm_model=os.getenv("OPENROUTER_LLM_MODEL", Secrets.openrouter_llm_model),
        openrouter_image_model=os.getenv("OPENROUTER_IMAGE_MODEL", Secrets.openrouter_image_model),
        openrouter_app_url=os.getenv("OPENROUTER_APP_URL", ""),
        openrouter_app_title=os.getenv("OPENROUTER_APP_TITLE", "Etsy Niche Automation"),
        etsy_api_key=os.getenv("ETSY_API_KEY", ""),
        etsy_api_secret=os.getenv("ETSY_API_SECRET", ""),
        etsy_shop_id=os.getenv("ETSY_SHOP_ID", ""),
        etsy_oauth_redirect=os.getenv("ETSY_OAUTH_REDIRECT", Secrets.etsy_oauth_redirect),
        etsy_access_token=os.getenv("ETSY_ACCESS_TOKEN", ""),
        etsy_refresh_token=os.getenv("ETSY_REFRESH_TOKEN", ""),
        etsy_publish_mode=os.getenv("ETSY_PUBLISH_MODE", "draft"),
    )

    if config_path is None:
        for candidate in (ROOT / "config.yaml", ROOT / "config.example.yaml"):
            if candidate.exists():
                config_path = candidate
                break
    yaml_cfg = _load_yaml(Path(config_path)) if config_path else _DEFAULT_YAML

    DATA_DIR.mkdir(exist_ok=True)
    return Config(
        secrets=secrets,
        research=yaml_cfg["research"],
        products=yaml_cfg["products"],
        etsy=yaml_cfg["etsy"],
    )
