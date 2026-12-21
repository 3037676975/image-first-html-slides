#!/usr/bin/env python3
"""Extract isolated transparent assets from one or more generated green sheets."""
from __future__ import annotations

import argparse
import json
import math
import re
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

ASSET_NAME = re.compile(r"asset_([0-9]{3,})\.png")
Span = tuple[int, int, int]  # y, left, right (exclusive)


def consume_region(mask: bytearray, width: int, seed: int) -> Iterator[Span]:
    """Remove one four-connected region from a 0/255 mask, one scanline at a time."""
    pending = [seed]
    while pending:
        pos = pending.pop()
        if not mask[pos]:
            continue
        row = pos - pos % width
        left = max(row, mask.rfind(0, row, pos) + 1)
        right = mask.find(0, pos, row + width)
        if right == -1:
            right = row + width
        mask[left:right] = bytes(right - left)
        yield row // width, left - row, right - row

        for offset in (-width, width):
            start, stop = left + offset, right + offset
            if start < 0 or stop > len(mask):
                continue
            # One seed per overlapping run. Diagonal contact does not merge assets.
            while (start := mask.find(255, start, stop)) != -1:
                pending.append(start)
                start = mask.find(0, start, stop)
                if start == -1:
                    break


def foreground_mask(img: Image.Image) -> Image.Image:
    """Exclude transparent pixels and only the green reachable from the perimeter."""
    r, g, b, a = img.split()
    green = ImageChops.darker(
        g.point(lambda v: 255 if v > 215 else 0),
        ImageChops.lighter(r, b).point(lambda v: 255 if v < 45 else 0),
    )
    opaque = a.point(lambda v: 255 if v else 0)
    candidates = ImageChops.lighter(green, ImageChops.invert(opaque))
    # An extra one-pixel border connects all four sides to a single flood seed.
    padded = ImageOps.expand(candidates, 1, fill=255)
    remaining = bytearray(padded.tobytes())
    for _ in consume_region(remaining, padded.width, 0):
        pass
    enclosed = Image.frombytes("L", padded.size, bytes(remaining)).crop(
        (1, 1, img.width + 1, img.height + 1)
    )
    return ImageChops.darker(opaque, ImageChops.lighter(ImageChops.invert(green), enclosed))


def find_components(mask: Image.Image, minimum: int):
    pixels = bytearray(mask.tobytes())
    components = []
    start = 0
    while (start := pixels.find(255, start)) != -1:
        spans = list(consume_region(pixels, mask.width, start))
        count = sum(right - left for _, left, right in spans)
        if count >= minimum:
            box = (min(s[1] for s in spans), spans[0][0],
                   max(s[2] for s in spans), max(s[0] for s in spans) + 1)
            components.append((box, count, spans))
    return sorted(components, key=lambda c: (c[0][1], c[0][0]))


def is_green_spill(px: tuple[int, int, int, int], strong: bool) -> bool:
    r, g, b, a = px
    if a == 0:
        return False
    if strong:
        return g > 145 and g > r * 1.12 and g > b * 1.08
    return g > 155 and g > r * 1.18 and g > b * 1.12


def isolate(img: Image.Image, spans: list[Span], box: tuple[int, int, int, int],
            strong: bool) -> Image.Image:
    """Copy only this component, even where neighboring bounding boxes overlap."""
    x0, y0, x1, y1 = box
    crop = Image.new("RGBA", (x1 - x0, y1 - y0))
    mask = Image.new("L", crop.size)
    draw = ImageDraw.Draw(mask)
    for y, left, right in spans:
        draw.line((left - x0, y - y0, right - 1 - x0, y - y0), fill=255)
    crop.paste(img.crop(box), mask=mask)

    pixels = crop.load()
    content = greenish = whiteish = 0
    for y, left, right in spans:
        content += right - left
        for x in range(left, right):
            px = pixels[x - x0, y - y0]
            greenish += is_green_spill(px, strong)
            whiteish += min(px[:3]) > 210
    if greenish / content > 0.32 and whiteish / content < 0.35:
        return crop

    # Keep the original spill treatment on exposed edges, including zero padding.
    alpha = ImageOps.expand(mask, 1, fill=0).load()
    for y, left, right in spans:
        v = y - y0
        for u in range(left - x0, right - x0):
            if (u in (left - x0, right - x0 - 1) or not alpha[u + 1, v]
                    or not alpha[u + 1, v + 2]):
                px = pixels[u, v]
                if is_green_spill(px, strong):
                    r, g, b, a = px
                    pixels[u, v] = (r, int(g * 0.72), b, a)
    return crop


def make_preview(files: list[Path], preview_path: Path) -> None:
    cell_w, cell_h, cols = 180, 150, min(8, len(files))
    rows = math.ceil(len(files) / cols)
    sheet = Image.new("RGBA", (cols * cell_w, rows * cell_h), (245, 247, 252, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for i, file in enumerate(files):
        with Image.open(file) as original:
            img = original.convert("RGBA")
        img.thumbnail((150, 110), Image.LANCZOS)
        x = (i % cols) * cell_w + (cell_w - img.width) // 2
        y = (i // cols) * cell_h + 12
        sheet.alpha_composite(img, (x, y))
        draw.text(((i % cols) * cell_w + 8, (i // cols) * cell_h + 128),
                  file.name, fill=(40, 50, 70, 255), font=font)
    sheet.save(preview_path)


def extract_sheet(source: Path, stage: Path, first: int, args: argparse.Namespace) -> list[dict]:
    with Image.open(source) as original:
        img = original.convert("RGBA")
    w, h = img.size
    mask = foreground_mask(img)
    if mask.getextrema() == (255, 255):
        raise ValueError(f"{source}: no external green or transparent background found")
    components = find_components(mask, args.min_component)
    if not components:
        raise ValueError(f"{source}: no assets found (check --min-component and background)")
    records = []
    for idx, (bbox, count, spans) in enumerate(components, first):
        x0, y0, x1, y1 = bbox
        if x0 == 0 or y0 == 0 or x1 == w or y1 == h:
            raise ValueError(f"{source}: asset {bbox} touches the sheet edge; add a green margin")
        pad = min(args.padding, args.recrop_padding)
        box = (max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad))
        output = isolate(img, spans, box, args.edge_mode == "strong")
        name = f"asset_{idx:03d}.png"
        output.save(stage / name)
        records.append({
            "file": name,
            "source": source.name,
            "type": "transparent",
            "usage": "generated visual asset",
            "source_bbox": list(bbox),
            "source_size": [w, h],
            "crop_size": [min(w, x1 + args.padding) - max(0, x0 - args.padding),
                          min(h, y1 + args.padding) - max(0, y0 - args.padding)],
            "output_size": list(output.size),
            "transparency": "external green flood-fill alpha, component isolation, green-spill cleanup",
            "padding": args.padding,
            "recrop_padding": args.recrop_padding,
            "cleanup_mode": args.edge_mode,
            "pixel_count": count,
        })
    return records


def previous_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("file"), str)
        or not ASSET_NAME.fullmatch(item["file"]) for item in records
    ):
        raise ValueError(f"{path}: expected an extractor manifest with numbered PNG files")
    return records


def run(args: argparse.Namespace) -> None:
    out, manifest, preview = args.out_dir, args.manifest, args.preview
    sources = args.source or [Path("green_source.png")]
    old = previous_records(manifest)
    managed = {out / item["file"] for item in old}
    index = 1
    if args.keep_existing:
        if any(not path.is_file() for path in managed):
            raise ValueError("previous manifest references missing assets; check --out-dir")
        indices = [int(match[1]) for path in out.glob("asset_*.png")
                   if (match := ASSET_NAME.fullmatch(path.name))]
        index = max(indices, default=0) + 1

    # Validate every input and render the preview before replacing any old output.
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        new = []
        for source in sources:
            new.extend(extract_sheet(source, stage, index + len(new), args))
        if args.expected_count is not None and len(new) != args.expected_count:
            raise ValueError(f"expected {args.expected_count} new assets, found {len(new)}")

        records = old + new if args.keep_existing else new
        targets = {out / item["file"] for item in new}
        outputs = [manifest, preview, *targets, *managed.difference(targets)]
        resolved = {p.resolve() for p in outputs}
        if len(resolved) != len(outputs) or resolved.intersection(p.resolve() for p in sources):
            raise ValueError("input and output paths must be distinct")
        if any(p.is_dir() for p in outputs):
            raise ValueError("an output path points to a directory")
        if any(p.exists() for p in targets - managed):
            raise ValueError("an untracked asset would be overwritten; use --keep-existing or a fresh directory")

        files = [out / item["file"] for item in old] if args.keep_existing else []
        files.extend(stage / item["file"] for item in new)
        manifest.parent.mkdir(parents=True, exist_ok=True)
        preview.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=preview.parent) as pdir, TemporaryDirectory(dir=manifest.parent) as mdir:
            staged_preview = Path(pdir) / "preview.png"
            staged_manifest = Path(mdir) / "manifest.json"
            make_preview(files, staged_preview)
            staged_manifest.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            for path in targets:
                (stage / path.name).replace(path)
            staged_preview.replace(preview)
            staged_manifest.replace(manifest)
        if not args.keep_existing:
            for path in managed - targets:
                path.unlink(missing_ok=True)
    print(f"exported {len(new)} assets ({len(records)} total)\nmanifest: {manifest}\npreview: {preview}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, action="append", help="repeat for additional sheets")
    parser.add_argument("--out-dir", type=Path, default=Path("assets"))
    parser.add_argument("--manifest", type=Path, default=Path("asset_manifest.json"))
    parser.add_argument("--preview", type=Path, default=Path("asset_preview.png"))
    parser.add_argument("--min-component", type=int, default=220)
    parser.add_argument("--padding", type=int, default=10)
    parser.add_argument("--recrop-padding", type=int, default=6)
    parser.add_argument("--edge-mode", choices=("normal", "strong"), default="normal")
    parser.add_argument("--keep-existing", action="store_true", help="append to the existing manifest")
    parser.add_argument("--expected-count", type=int, help="required number of newly extracted assets")
    args = parser.parse_args()
    if args.min_component < 1 or min(args.padding, args.recrop_padding) < 0:
        parser.error("minimum component must be positive and padding nonnegative")
    try:
        run(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
