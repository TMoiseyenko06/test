"""Create a digital-download DRAFT listing on Etsy from a GeneratedProduct.

Sequence (per Etsy's Listings tutorial):
  1. POST createDraftListing  (type=download, draft state)
  2. POST uploadListingImage  (>=1 image required before it can go active)
  3. POST uploadListingFile    (the actual digital file(s) the buyer downloads)
  4. (optional) PATCH state=active to publish — only if publish_mode == 'publish'

We stop at draft by default. Publishing is gated behind an explicit config
flag because live, auto-published AI listings are the risky part (both for
listing quality and Etsy's evolving content policies).

Docs: https://developer.etsy.com/documentation/tutorials/listings/
"""
from __future__ import annotations

from pathlib import Path

from ..products.models import GeneratedProduct
from .client import EtsyClient, EtsyError


def create_draft_listing(
    client: EtsyClient,
    product: GeneratedProduct,
    etsy_cfg: dict,
    *,
    publish: bool = False,
    log=print,
) -> dict:
    shop_id = client.resolve_shop_id()
    spec = product.spec

    # 1. draft listing
    body = {
        "quantity": int(etsy_cfg.get("quantity", 999)),
        "title": spec.title[:140],
        "description": spec.description or spec.title,
        "price": float(spec.price),
        "who_made": etsy_cfg.get("who_made", "i_did"),
        "when_made": etsy_cfg.get("when_made", "made_to_order"),
        "taxonomy_id": int(etsy_cfg.get("taxonomy_id", 2078)),
        "type": "download",                     # digital product
        "is_supply": bool(etsy_cfg.get("is_supply", False)),
        "tags": spec.tags[: etsy_cfg.get("tags_max", 13)],
        "should_auto_renew": False,
    }
    log(f"  creating draft listing: {spec.title!r}")
    listing = client.post(f"/shops/{shop_id}/listings", body)
    listing_id = listing["listing_id"]
    log(f"  -> listing_id {listing_id}")

    # 2. images (at least one is required to publish)
    for i, img in enumerate(product.preview_images + [product.hero_image]):
        _upload_image(client, shop_id, listing_id, Path(img), rank=i + 1, log=log)

    # 3. digital files
    for f in product.digital_files:
        _upload_file(client, shop_id, listing_id, Path(f), log=log)

    result = {
        "listing_id": listing_id,
        "shop_id": shop_id,
        "state": "draft",
        "url": f"https://www.etsy.com/listing/{listing_id}",
    }

    # 4. optional publish
    if publish:
        log("  publishing (state=active)...")
        client.patch(f"/shops/{shop_id}/listings/{listing_id}", {"state": "active"})
        result["state"] = "active"

    return result


def _upload_image(client, shop_id, listing_id, path: Path, rank: int, log=print) -> None:
    if not path.exists():
        log(f"    (skip image, missing: {path})")
        return
    log(f"    uploading image {path.name}")
    with path.open("rb") as fh:
        try:
            client.post_multipart(
                f"/shops/{shop_id}/listings/{listing_id}/images",
                data={"rank": rank},
                files={"image": (path.name, fh, "image/png")},
            )
        except EtsyError as exc:
            log(f"    image upload failed: {exc}")


def _upload_file(client, shop_id, listing_id, path: Path, log=print) -> None:
    if not path.exists():
        log(f"    (skip file, missing: {path})")
        return
    log(f"    uploading digital file {path.name}")
    with path.open("rb") as fh:
        try:
            client.post_multipart(
                f"/shops/{shop_id}/listings/{listing_id}/files",
                data={"name": path.name},
                files={"file": (path.name, fh, "application/octet-stream")},
            )
        except EtsyError as exc:
            log(f"    file upload failed: {exc}")
