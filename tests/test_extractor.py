"""Exercise the same CLI a user runs. All sheets are tiny synthetic test fixtures."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

EXTRACTOR = Path(__file__).resolve().parents[1] / "scripts" / "extract_green_source_assets.py"


class ExtractorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.assets = self.root / "assets"
        self.first = self.assets / "asset_001.png"
        self.sheet = Image.new("RGBA", (75, 40), "#00ff00")
        self.sheet.paste("red", (10, 10, 30, 30))
        self.sheet.save(self.root / "green_source.png")

    def extract(self, *args, success=True):
        result = subprocess.run([sys.executable, EXTRACTOR, *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 2, result.stderr)
        if not success:
            return result.stderr
        return json.loads((self.root / "asset_manifest.json").read_text(encoding="utf-8"))

    def test_overlapping_padding_excludes_adjacent_assets_and_dust(self):
        self.sheet.paste("blue", (33, 10, 53, 30))
        self.sheet.putpixel((8, 15), (255, 255, 255, 255))
        self.sheet.save(self.root / "green_source.png")
        records = self.extract("--expected-count", "2")
        self.assertEqual(records[0]["source_bbox"], [10, 10, 30, 30])
        self.assertEqual(records[1]["source_bbox"], [33, 10, 53, 30])
        for record, rgb in zip(records, [(255, 0, 0), (0, 0, 255)]):
            with Image.open(self.assets / record["file"]) as asset:
                self.assertEqual(asset.size, (32, 32))
                self.assertEqual(asset.getbbox(), (6, 6, 26, 26))
                self.assertCountEqual(asset.getcolors(), [(624, (0, 0, 0, 0)), (400, (*rgb, 255))])

    def test_transparent_pixels_and_enclosed_green_survive(self):
        self.sheet.paste("#00ff00", (12, 12, 18, 18))
        self.sheet.paste((0, 0, 0, 0), (19, 19, 23, 23))
        self.sheet.paste((25, 80, 220, 128), (24, 24, 27, 27))
        self.sheet.save(self.root / "green_source.png")
        records = self.extract("--padding", "0", "--edge-mode", "strong")
        self.assertEqual(records[0]["pixel_count"], 384)
        with Image.open(self.first) as asset:
            self.assertEqual(asset.size, (20, 20))
            self.assertEqual(asset.getpixel((4, 4)), (0, 255, 0, 255))
            self.assertEqual(asset.getpixel((10, 10))[3], 0)
            self.assertEqual(asset.getpixel((15, 15))[3], 128)

    def test_strong_cleanup_only_changes_exposed_spill(self):
        self.sheet.paste((118, 150, 115, 255), (12, 10, 16, 14))
        self.sheet.save(self.root / "green_source.png")
        self.extract("--recrop-padding", "0")
        with Image.open(self.first) as asset:
            self.assertEqual(asset.getpixel((2, 0))[1], 150)
        self.extract("--recrop-padding", "0", "--edge-mode", "strong")
        with Image.open(self.first) as asset:
            self.assertEqual(asset.getpixel((2, 0))[1], 108)
            self.assertEqual(asset.getpixel((2, 1))[1], 150)

    def test_minimum_and_diagonal_separation(self):
        self.sheet.paste("blue", (30, 30, 32, 32))
        self.sheet.save(self.root / "green_source.png")
        self.assertEqual(len(self.extract("--min-component", "5")), 1)
        self.assertEqual(len(self.extract("--min-component", "4")), 2)

    def test_multi_sheet_order_append_and_scoped_cleanup(self):
        self.sheet.paste("blue", (10, 10, 30, 30))
        self.sheet.save(self.root / "extra.png")
        records = self.extract("--source", "green_source.png", "--source", "extra.png")
        self.assertEqual([r["source"] for r in records], ["green_source.png", "extra.png"])
        before = self.first.read_bytes()
        records = self.extract("--keep-existing", "--source", "extra.png", "--expected-count", "1")
        self.assertEqual(records[-1]["file"], "asset_003.png")
        self.assertEqual(before, self.first.read_bytes())
        with Image.open(self.root / "asset_preview.png") as preview:
            self.assertEqual(preview.width, 3 * 180)
        custom = self.assets / "asset_custom.png"
        custom.write_bytes(b"handmade")
        self.extract()
        self.assertEqual(custom.read_bytes(), b"handmade")
        self.assertFalse((self.assets / "asset_002.png").exists())

    def test_failed_batch_keeps_last_good_output(self):
        self.extract()
        self.sheet.paste("blue", (10, 10, 30, 30))
        self.sheet.save(self.root / "other.png")
        self.sheet.paste("white", (0, 0, 20, 20))
        self.sheet.save(self.root / "clipped.png")
        Image.new("RGB", (40, 40), "#00ff00").save(self.root / "empty.png")
        Image.new("RGB", (40, 40), "white").save(self.root / "plain.png")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        for args in [
            ("--source", "other.png", "--source", "missing.png"),
            ("--source", "other.png", "--expected-count", "2"),
            ("--source", "clipped.png"), ("--source", "empty.png"),
            ("--source", "plain.png"), ("--padding", "-1"),
            ("--preview", "green_source.png"), ("--preview", "assets/asset_001.png"),
        ]:
            with self.subTest(args=args):
                self.extract(*args, success=False)
                self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_untracked_asset_is_not_replaced(self):
        self.assets.mkdir()
        self.first.write_bytes(b"untracked")
        self.assertIn("untracked", self.extract(success=False))
        records = self.extract("--keep-existing")
        self.assertEqual(records[0]["file"], "asset_002.png")
        self.assertEqual(self.first.read_bytes(), b"untracked")
