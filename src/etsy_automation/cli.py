"""Command-line entry point.

    python -m etsy_automation research   [--dry-run] [--top N]
    python -m etsy_automation generate   [--dry-run] [--from FILE] [--top N]
    python -m etsy_automation run        [--dry-run] [--top N]     # full pipeline
    python -m etsy_automation status                               # what's configured

Start with:  python -m etsy_automation run --dry-run
That exercises the whole flow (research -> generate -> draft preview) using
mock providers, with zero API keys and zero cost.
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import Config, load_config
from .pipeline import (
    generate_products,
    list_products,
    run_full_pipeline,
    save_opportunities,
)
from .research import Opportunity, discover_opportunities
from .research.models import KeywordStats


def _log(msg: str = "") -> None:
    print(msg, flush=True)


def cmd_status(config: Config, args) -> int:
    s = config.secrets
    _log("Configuration status")
    _log("-" * 40)
    _log(f"OpenRouter key   : {'set' if s.has_openrouter else 'MISSING'}")
    _log(f"  llm model      : {s.openrouter_llm_model}")
    _log(f"  image model    : {s.openrouter_image_model}")
    _log(f"Etsy api key     : {'set' if s.etsy_api_key else 'MISSING'}")
    _log(f"Etsy access token: {'set' if s.etsy_access_token else 'MISSING'}")
    _log(f"Etsy shop id     : {s.etsy_shop_id or 'MISSING'}")
    _log(f"Publish mode     : {s.etsy_publish_mode}")
    _log("")
    _log(f"Research-ready (Etsy competition) : {bool(s.etsy_api_key)}")
    _log(f"Full-research-ready (LLM signals) : {s.has_openrouter}")
    _log(f"Listing-ready (draft to Etsy)     : {s.has_etsy}")
    _log("")
    if not (s.has_openrouter or s.etsy_api_key):
        _log("No keys yet — everything below works with `--dry-run`.")
    return 0


def cmd_research(config: Config, args) -> int:
    opps = discover_opportunities(
        config, dry_run=args.dry_run, top_n=args.top, log=_log
    )
    _print_opportunities(opps)
    path = save_opportunities(opps)
    _log(f"\nSaved -> {path}")
    return 0


def cmd_generate(config: Config, args) -> int:
    if args.from_file:
        opps = _load_opportunities(args.from_file)[: args.top]
        _log(f"Loaded {len(opps)} opportunities from {args.from_file}")
    else:
        opps = discover_opportunities(
            config, dry_run=args.dry_run, top_n=args.top, log=_log
        )
    products = generate_products(config, opps, dry_run=args.dry_run, log=_log)
    _log(f"\nGenerated {len(products)} product(s):")
    for p in products:
        _log(f"  - {p.spec.title}")
        _log(f"    dir: {p.output_dir}")
    return 0


def cmd_list(config: Config, args) -> int:
    opps = (
        _load_opportunities(args.from_file)[: args.top]
        if args.from_file
        else discover_opportunities(config, dry_run=args.dry_run, top_n=args.top, log=_log)
    )
    products = generate_products(config, opps, dry_run=args.dry_run, log=_log)
    results = list_products(config, products, dry_run=args.dry_run, log=_log)
    _log(json.dumps(results, indent=2))
    return 0


def cmd_run(config: Config, args) -> int:
    result = run_full_pipeline(config, dry_run=args.dry_run, top_n=args.top, log=_log)
    _log("")
    _print_listing_summary(result["listings"])
    return 0


def _print_opportunities(opps: list[Opportunity]) -> None:
    _log("\nTop opportunities")
    _log("-" * 72)
    for o in opps:
        s = o.stats
        _log(f"[{o.score:.3f}] {o.keyword}")
        _log(
            f"        demand={s.demand_index:<5} listings={s.active_listings:<7} "
            f"avg_price=${s.avg_price:<6} favs/listing={s.avg_favorites}"
        )
        if o.gap:
            gap = o.gap.get("gap", "")
            _log(f"        gap: {gap[:100]}{'...' if len(gap) > 100 else ''}")
            _log(f"        idea: {o.gap.get('product_concept', '')[:100]}")


def _print_listing_summary(listings: list[dict]) -> None:
    _log("Listing summary")
    _log("-" * 40)
    for l in listings:
        _log(f"  {l.get('state','?'):<12} {l.get('title') or l.get('url') or ''}")
        if l.get("url"):
            _log(f"               {l['url']}")


def _load_opportunities(path: str) -> list[Opportunity]:
    data = json.loads(open(path).read())
    out = []
    for d in data:
        stats = KeywordStats(**d.get("stats", {"keyword": d["keyword"]}))
        out.append(
            Opportunity(
                keyword=d["keyword"],
                seed=d.get("seed", ""),
                score=d.get("score", 0.0),
                stats=stats,
                rationale=d.get("rationale", ""),
                gap=d.get("gap", {}),
            )
        )
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="etsy_automation",
        description="Etsy niche research + digital-product generation + listing.",
    )
    p.add_argument("--config", help="path to config.yaml", default=None)
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp):
        sp.add_argument("--dry-run", action="store_true", help="use mock providers, no API calls")
        sp.add_argument("--top", type=int, default=5, help="how many opportunities to keep")

    sp = sub.add_parser("status", help="show what's configured")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("research", help="find & rank niche opportunities")
    add_common(sp)
    sp.set_defaults(func=cmd_research)

    sp = sub.add_parser("generate", help="generate products for opportunities")
    add_common(sp)
    sp.add_argument("--from", dest="from_file", help="load opportunities from a saved JSON file")
    sp.set_defaults(func=cmd_generate)

    sp = sub.add_parser("list", help="generate + create Etsy draft listings")
    add_common(sp)
    sp.add_argument("--from", dest="from_file", help="load opportunities from a saved JSON file")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("run", help="full pipeline: research -> generate -> list")
    add_common(sp)
    sp.set_defaults(func=cmd_run)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)
    try:
        return args.func(config, args)
    except KeyboardInterrupt:
        _log("\nInterrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
