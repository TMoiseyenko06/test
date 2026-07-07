"""Printable wall-art generator.

Given a ProductSpec, produce a complete, listable digital product:

  * a hero image (the design) via OpenRouter's image model
  * multiple print-ready sizes cropped to standard aspect ratios (PNG, 300 DPI)
  * a "how to print" instructions PDF
  * a single ZIP the buyer downloads
  * a preview/mockup image for the listing

In --dry-run (no OpenRouter key) it renders a labeled placeholder with Pillow
so the whole packaging path still runs and produces real files on disk.
"""
from __future__ import annotations

import re
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..config import Config
from ..llm import OpenRouterClient
from .models import GeneratedProduct, ProductSpec

DPI = 300


def build_wall_art_product(
    spec: ProductSpec,
    config: Config,
    output_root: Path,
    *,
    client: OpenRouterClient | None = None,
    log=print,
) -> GeneratedProduct:
    slug = _slugify(spec.keyword)
    out = output_root / slug
    out.mkdir(parents=True, exist_ok=True)

    # 1. hero design
    if client is not None:
        log(f"  generating hero image via {config.secrets.openrouter_image_model}...")
        img_bytes = client.generate_image(_full_image_prompt(spec)).data
        hero = Image.open(BytesIO(img_bytes)).convert("RGB")
    else:
        log("  [dry-run] rendering placeholder hero image...")
        hero = _placeholder_image(spec)

    hero_path = out / "hero.png"
    hero.save(hero_path, "PNG")

    # 2. print sizes (cropped to each aspect ratio, upsampled to 300 DPI)
    sizes = config.products.get("wall_art_sizes", [[24, 36], [16, 24], [12, 18], [8, 12]])
    print_files: list[Path] = []
    for w_in, h_in in sizes:
        sized = _fit_to_ratio(hero, w_in, h_in)
        fname = out / f"{slug}_{w_in}x{h_in}in.png"
        sized.save(fname, "PNG", dpi=(DPI, DPI))
        print_files.append(fname)

    # 3. instructions PDF
    pdf_path = _write_instructions_pdf(out, spec, sizes)

    # 4. ZIP the deliverable
    zip_path = out / f"{slug}_printable_set.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in print_files + [pdf_path]:
            zf.write(f, arcname=f.name)

    # 5. a simple framed preview for the listing
    preview = _make_preview(hero, out, slug)

    return GeneratedProduct(
        spec=spec,
        output_dir=out,
        hero_image=hero_path,
        digital_files=[zip_path],
        preview_images=[preview],
        notes=f"{len(print_files)} sizes bundled at {DPI} DPI",
    )


# --------------------------------------------------------------------------
def _full_image_prompt(spec: ProductSpec) -> str:
    style = f" Style: {spec.style}." if spec.style else ""
    return (
        f"{spec.image_prompt}.{style} Gallery-quality printable wall art, "
        "high detail, balanced composition, print-ready, no watermark, no text."
    )


def _fit_to_ratio(img: Image.Image, w_in: float, h_in: float) -> Image.Image:
    """Center-crop `img` to the target aspect ratio, then resize to w_in x h_in
    at 300 DPI."""
    target_w, target_h = int(w_in * DPI), int(h_in * DPI)
    target_ratio = target_w / target_h
    src_ratio = img.width / img.height

    if src_ratio > target_ratio:
        # source too wide -> crop width
        new_w = int(img.height * target_ratio)
        left = (img.width - new_w) // 2
        box = (left, 0, left + new_w, img.height)
    else:
        new_h = int(img.width / target_ratio)
        top = (img.height - new_h) // 2
        box = (0, top, img.width, top + new_h)
    cropped = img.crop(box)
    return cropped.resize((target_w, target_h), Image.LANCZOS)


def _write_instructions_pdf(out: Path, spec: ProductSpec, sizes: list) -> Path:
    pdf_path = out / "PRINTING_INSTRUCTIONS.pdf"
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.units import inch
        from reportlab.pdfgen import canvas

        c = canvas.Canvas(str(pdf_path), pagesize=letter)
        width, height = letter
        y = height - inch
        c.setFont("Helvetica-Bold", 18)
        c.drawString(inch, y, "Thank you for your purchase!")
        y -= 0.5 * inch
        c.setFont("Helvetica", 11)
        lines = [
            f"Product: {spec.title}",
            "",
            "This bundle includes these print-ready sizes (300 DPI PNG):",
        ] + [f"   - {w} x {h} inches" for w, h in sizes] + [
            "",
            "How to print:",
            "  1. Choose the size closest to your frame.",
            "  2. Print at home, or upload to a print shop (e.g. a local shop,",
            "     office store, or online lab). Select 'fit to size', no scaling.",
            "  3. For best results use matte or semi-gloss photo paper.",
            "",
            "This is a DIGITAL download. No physical item will be shipped.",
            "For personal use. Please do not resell or redistribute the files.",
        ]
        for line in lines:
            c.drawString(inch, y, line)
            y -= 0.28 * inch
        c.showPage()
        c.save()
    except Exception:
        # reportlab missing/broken -> drop a txt fallback so the ZIP still works
        pdf_path = out / "PRINTING_INSTRUCTIONS.txt"
        pdf_path.write_text(
            f"{spec.title}\nDigital download. Sizes: {sizes}. For personal use.\n"
        )
    return pdf_path


def _make_preview(hero: Image.Image, out: Path, slug: str) -> Path:
    """A neutral 'matted' preview so the listing image looks like framed art."""
    canvas = Image.new("RGB", (1500, 1500), (245, 243, 238))
    art = hero.copy()
    art.thumbnail((1050, 1050), Image.LANCZOS)
    x = (canvas.width - art.width) // 2
    y = (canvas.height - art.height) // 2
    # thin dark border to suggest a frame
    border = Image.new("RGB", (art.width + 24, art.height + 24), (40, 40, 40))
    canvas.paste(border, (x - 12, y - 12))
    canvas.paste(art, (x, y))
    preview = out / f"{slug}_preview.png"
    canvas.save(preview, "PNG")
    return preview


def _placeholder_image(spec: ProductSpec) -> Image.Image:
    """Deterministic placeholder used in dry-run so packaging still produces
    real files without calling any image API."""
    img = Image.new("RGB", (1024, 1536), (232, 226, 214))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 40)
        small = ImageFont.truetype("DejaVuSans.ttf", 24)
    except Exception:
        font = ImageFont.load_default()
        small = ImageFont.load_default()
    draw.rectangle([40, 40, 984, 1496], outline=(120, 110, 95), width=4)
    _centered(draw, "PLACEHOLDER", 700, font, (90, 80, 65), img.width)
    _centered(draw, "(dry-run — no image API called)", 760, small, (120, 110, 95), img.width)
    _centered(draw, spec.keyword[:40], 820, small, (70, 60, 50), img.width)
    return img


def _centered(draw, text, y, font, fill, width):
    try:
        w = draw.textlength(text, font=font)
    except Exception:
        w = len(text) * 10
    draw.text(((width - w) / 2, y), text, font=font, fill=fill)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "product"
