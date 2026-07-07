"""End-to-end orchestration: research -> generate -> list.

This is the glue the CLI calls. Each stage is independently usable, but
`run_full_pipeline` chains them: find the best opportunities, build a product
for each, and create an Etsy draft for each built product.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import Config, DATA_DIR
from .llm import OpenRouterClient
from .products import ProductSpec, build_wall_art_product
from .products.models import GeneratedProduct
from .research import Opportunity, discover_opportunities


def _openrouter(config: Config) -> OpenRouterClient | None:
    if not config.secrets.has_openrouter:
        return None
    return OpenRouterClient(
        api_key=config.secrets.openrouter_api_key,
        llm_model=config.secrets.openrouter_llm_model,
        image_model=config.secrets.openrouter_image_model,
        app_url=config.secrets.openrouter_app_url,
        app_title=config.secrets.openrouter_app_title,
    )


def save_opportunities(opps: list[Opportunity], label: str = "research") -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = DATA_DIR / f"{label}-{ts}.json"
    path.write_text(json.dumps([o.to_dict() for o in opps], indent=2))
    return path


def generate_products(
    config: Config,
    opportunities: list[Opportunity],
    *,
    dry_run: bool = False,
    log=print,
) -> list[GeneratedProduct]:
    client = None if dry_run else _openrouter(config)
    out_root = DATA_DIR / "products"
    products: list[GeneratedProduct] = []
    for opp in opportunities:
        spec = ProductSpec.from_opportunity(opp, config.products | config.etsy)
        log(f"Generating product for: {opp.keyword}  (${spec.price})")
        product = build_wall_art_product(spec, config, out_root, client=client, log=log)
        products.append(product)
        log(f"  -> {product.output_dir}  ({product.notes})")
    return products


def list_products(
    config: Config,
    products: list[GeneratedProduct],
    *,
    dry_run: bool = False,
    log=print,
) -> list[dict]:
    if dry_run or not config.secrets.has_etsy:
        log(
            "[skip listing] "
            + ("dry-run mode." if dry_run else "Etsy credentials not configured.")
        )
        return [_listing_preview(p) for p in products]

    # imported lazily so research/generate work without Etsy deps configured
    from .etsy import EtsyClient, create_draft_listing

    client = EtsyClient(
        api_key=config.secrets.etsy_api_key,
        access_token=config.secrets.etsy_access_token,
        refresh_token=config.secrets.etsy_refresh_token,
        shop_id=config.secrets.etsy_shop_id,
        token_file=DATA_DIR / "etsy_tokens.json",
    )
    publish = config.secrets.etsy_publish_mode.lower() == "publish"
    results = []
    for product in products:
        res = create_draft_listing(
            client, product, config.etsy, publish=publish, log=log
        )
        log(f"  listing {res['state']}: {res['url']}")
        results.append(res)
    return results


def run_full_pipeline(
    config: Config,
    *,
    dry_run: bool = False,
    top_n: int = 3,
    log=print,
) -> dict:
    log("=" * 64)
    log("STAGE 1/3  RESEARCH")
    opps = discover_opportunities(config, dry_run=dry_run, top_n=top_n, log=log)
    saved = save_opportunities(opps)
    log(f"Saved research to {saved}")

    log("=" * 64)
    log("STAGE 2/3  GENERATE")
    products = generate_products(config, opps, dry_run=dry_run, log=log)

    log("=" * 64)
    log("STAGE 3/3  LIST (draft)")
    listings = list_products(config, products, dry_run=dry_run, log=log)

    log("=" * 64)
    log(f"Done. {len(opps)} opportunities -> {len(products)} products -> "
        f"{len(listings)} listings.")
    return {
        "opportunities": [o.to_dict() for o in opps],
        "products": [str(p.output_dir) for p in products],
        "listings": listings,
    }


def _listing_preview(product: GeneratedProduct) -> dict:
    return {
        "state": "not_listed",
        "title": product.spec.title,
        "price": product.spec.price,
        "tags": product.spec.tags,
        "files": [str(f) for f in product.digital_files],
        "url": None,
    }
