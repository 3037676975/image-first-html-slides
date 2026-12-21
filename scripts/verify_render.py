#!/usr/bin/env python3
"""Compare a reference and a browser screenshot at native pixel size."""
from __future__ import annotations

import argparse
import html
import json
from io import BytesIO
from pathlib import Path
from string import Template

from PIL import Image, ImageChops, ImageOps


def load_rgb(path: Path) -> Image.Image:
    with Image.open(path) as image:
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
    result = Image.new("RGB", rgba.size, "white")
    result.paste(rgba, mask=rgba.getchannel("A"))
    return result


def stats(mask: Image.Image) -> dict:
    changed = mask.histogram()[255]
    total = mask.width * mask.height
    return {"changed_pixels": changed, "total_pixels": total, "diff_ratio": changed / total}


def measure_items(path: Path, mask: Image.Image) -> list[dict]:
    """Measure only explicitly located inventory items, allowing nested components."""
    inventory = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(inventory, dict) or not isinstance(inventory.get("regions"), list):
        raise ValueError("inventory must contain a 'regions' list")
    if "reference_size" in inventory and inventory["reference_size"] != list(mask.size):
        raise ValueError(f"inventory reference_size must match the screenshot: {list(mask.size)}")
    items = []
    for region in inventory["regions"]:
        if not isinstance(region, dict) or not isinstance(region.get("items"), list):
            raise ValueError("each inventory region needs an 'items' list")
        for item in region["items"]:
            if not isinstance(item, dict):
                raise ValueError("inventory items must be objects")
            if "bbox" not in item:
                continue
            name, box = item.get("id"), item["bbox"]
            if not isinstance(name, str) or not name.strip():
                raise ValueError("each measured item needs a nonempty string id")
            if not (isinstance(box, list) and len(box) == 4 and all(type(v) is int for v in box)
                    and 0 <= box[0] < box[2] <= mask.width and 0 <= box[1] < box[3] <= mask.height):
                raise ValueError(f"{name}: bbox must be [left, top, right, bottom] within the screenshot")
            items.append({"id": name, "bbox": box, **stats(mask.crop(tuple(box)))})
    if not items:
        raise ValueError("no items with screenshot bbox coordinates found in inventory")
    return sorted(items, key=lambda item: item["diff_ratio"], reverse=True)


def compare(reference: Image.Image, render: Image.Image, threshold: int) -> Image.Image:
    if reference.size != render.size:
        raise ValueError(f"size mismatch: reference {reference.size}, render {render.size}. "
                         "Match the viewport and device pixel ratio before comparing.")
    r, g, b = ImageChops.difference(reference, render).split()
    delta = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return delta.point(lambda v: 255 if v > threshold else 0)


def render_report(report: dict) -> str:
    template = Template(Path(__file__).with_name("comparison_template.html").read_text(encoding="utf-8"))
    rows = "".join(
        f'<tr><th scope="row">{html.escape(item["id"])}</th>'
        f'<td>{", ".join(map(str, item["bbox"]))}</td>'
        f'<td>{item["changed_pixels"]:,}</td><td>{item["diff_ratio"]:.3%}</td></tr>'
        for item in report["items"]
    )
    limit = report["max_diff_ratio"]
    status = "仅测量" if limit is None else "通过" if report["passed"] else "超出上限"
    return template.substitute(
        width=report["width"], height=report["height"], status=status,
        limit="未设差异上限" if limit is None else f"差异上限 {limit:.3%}",
        ratio=f'{report["diff_ratio"]:.3%}', count=f'{report["changed_pixels"]:,}',
        threshold=report["threshold"], rows=rows, hidden="" if rows else "hidden",
    )


def capture(path: Path, size: tuple[int, int], dpr: int) -> Image.Image:
    """Capture a trusted local static page without contacting external services."""
    if not path.is_file():
        raise ValueError(f"HTML file not found: {path}")
    if any(value % dpr for value in size):
        raise ValueError("reference dimensions must be divisible by --dpr")
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError("install playwright and run 'python -m playwright install chromium'") from exc
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(
                viewport={"width": size[0] // dpr, "height": size[1] // dpr},
                device_scale_factor=dpr, reduced_motion="reduce", offline=True,
            )
            failed = []
            page.on("requestfailed", lambda request: failed.append(request.url))
            page.goto(path.resolve().as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready")
            page.locator("img").evaluate_all(
                "images => Promise.all(images.map(img => { img.loading = 'eager'; return img.decode() }))"
            )
            data = page.screenshot(animations="disabled", caret="hide")
            browser.close()
            if failed:
                raise ValueError(f"failed to load page resource: {failed[0]}")
    except Error as exc:
        raise ValueError(f"Chromium capture failed: {exc}") from exc
    with Image.open(BytesIO(data)) as image:
        return image.convert("RGB")


def verify(args: argparse.Namespace) -> bool:
    reference = load_rgb(args.reference)
    out = args.out_dir
    side, diff = out / "comparison_side_by_side.png", out / "comparison_diff.png"
    metrics, viewer = out / "comparison.json", out / "comparison.html"
    screenshot = out / "verification_render.png"
    outputs = [side, diff, metrics, viewer]
    if args.html:
        outputs.append(screenshot)
    inputs = {p.resolve() for p in (args.reference, args.render, args.html, args.inventory) if p}
    if any(p.resolve() in inputs for p in outputs):
        raise ValueError("choose a separate --out-dir to avoid overwriting an input")
    if any(p.is_dir() or p.is_symlink() for p in outputs):
        raise ValueError("report output paths must be regular files")
    render = capture(args.html, reference.size, args.dpr) if args.html else load_rgb(args.render)
    mask = compare(reference, render, args.threshold)
    report = {
        "width": mask.width, "height": mask.height, "threshold": args.threshold,
        **stats(mask), "diff_bbox": mask.getbbox(), "max_diff_ratio": args.max_diff_ratio,
        "items": measure_items(args.inventory, mask) if args.inventory else [],
    }
    limit = args.max_diff_ratio
    report["passed"] = None if limit is None else report["diff_ratio"] <= limit
    page = render_report(report)

    out.mkdir(parents=True, exist_ok=True)
    if args.html:
        render.save(screenshot)
    pair = Image.new("RGB", (mask.width * 2, mask.height))
    pair.paste(reference)
    pair.paste(render, (mask.width, 0))
    pair.save(side)
    del pair

    highlighted = ImageOps.colorize(render.convert("L"), "#8491a5", "#f3f6fa")
    highlighted.paste("#dc2455", (0, 0, mask.width, mask.height), mask)
    highlighted.save(diff)
    metrics.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    viewer.write_text(page, encoding="utf-8")
    print(f'{report["changed_pixels"]:,} of {report["total_pixels"]:,} pixels differ '
          f'({report["diff_ratio"]:.4%})\nreport: {viewer}')
    return report["passed"] is not False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--render", type=Path, help="browser screenshot (default: verification_render.png)")
    source.add_argument("--html", type=Path, help="capture trusted local HTML with optional Playwright")
    parser.add_argument("--dpr", type=int, help="device pixel ratio for --html (default: 1)")
    parser.add_argument("--out-dir", type=Path, default=Path("."))
    parser.add_argument("--inventory", type=Path, help="optional JSON inventory with screenshot bboxes")
    parser.add_argument("--threshold", type=int, default=12, help="ignore RGB channel differences up to 12 by default")
    parser.add_argument("--max-diff-ratio", type=float, help="exit 1 if the changed fraction exceeds this value")
    args = parser.parse_args()
    if args.dpr is not None and (not args.html or args.dpr < 1):
        parser.error("--dpr requires --html and must be a positive integer")
    args.dpr = args.dpr or 1
    if not args.html and not args.render:
        args.render = Path("verification_render.png")
    if not 0 <= args.threshold <= 255:
        parser.error("--threshold must be between 0 and 255")
    if args.max_diff_ratio is not None and not 0 <= args.max_diff_ratio <= 1:
        parser.error("--max-diff-ratio must be between 0 and 1")
    try:
        passed = verify(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if not passed:
        parser.exit(1, "changed fraction exceeds --max-diff-ratio\n")


if __name__ == "__main__":
    main()
