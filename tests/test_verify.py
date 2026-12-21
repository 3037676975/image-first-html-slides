import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_render.py"


class VerifyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "review"
        self.render = self.root / "verification_render.png"
        self.image = Image.new("RGB", (20, 10), "white")
        self.image.save(self.root / "source.png")
        self.image.save(self.render)

    def run_verify(self, *args, code=0):
        result = subprocess.run([sys.executable, SCRIPT, "--reference", "source.png",
                                 "--out-dir", "review", *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        if code == 2:
            return result.stderr
        return json.loads((self.out / "comparison.json").read_text(encoding="utf-8"))

    def test_same_pixels_including_alpha_composited_over_white(self):
        Image.new("RGBA", (20, 10), (0, 100, 200, 0)).save(self.render)
        report = self.run_verify("--threshold", "0")
        self.assertEqual(report["changed_pixels"], 0)
        self.assertIsNone(report["diff_bbox"])
        self.assertIsNone(report["passed"])

    def test_threshold_is_exclusive_and_ratio_limit_is_inclusive(self):
        self.image.paste((243, 255, 255), (0, 0, 5, 5))
        self.image.paste((255, 242, 255), (10, 2, 15, 6))
        self.image.save(self.render)
        report = self.run_verify("--max-diff-ratio", "0.1")
        self.assertTrue(report["passed"])
        self.assertEqual(report["diff_bbox"], [10, 2, 15, 6])
        self.assertEqual(report["changed_pixels"], 20)
        self.assertEqual(report["diff_ratio"], 0.1)
        report = self.run_verify("--max-diff-ratio", "0.099", code=1)
        self.assertFalse(report["passed"])
        with Image.open(self.out / "comparison_side_by_side.png") as pair:
            self.assertEqual(pair.size, (40, 10))
            self.assertEqual(pair.getpixel((11, 3)), (255, 255, 255))
            self.assertEqual(pair.getpixel((31, 3)), (255, 242, 255))
        with Image.open(self.out / "comparison_diff.png") as diff:
            self.assertEqual(diff.size, (20, 10))
            self.assertEqual(diff.getpixel((11, 3)), (220, 36, 85))
            self.assertNotEqual(diff.getpixel((0, 0)), (220, 36, 85))
        self.assertTrue((self.out / "comparison.html").is_file())

    def test_rejects_mismatched_sizes_and_invalid_limits(self):
        self.assertIn("threshold", self.run_verify("--threshold", "-1", code=2))
        self.assertIn("ratio", self.run_verify("--max-diff-ratio", "1.02", code=2))
        Image.new("RGB", (40, 20)).save(self.render)
        self.assertIn("size mismatch", self.run_verify(code=2))
        self.assertFalse(self.out.exists())

    def test_capture_path_and_scale_checks_before_browser_launch(self):
        self.assertIn("requires --html", self.run_verify("--dpr", "2", code=2))
        self.assertIn("not found", self.run_verify("--html", "missing.html", code=2))
        (self.root / "page.html").write_text("<p>Local test</p>", encoding="utf-8")
        self.assertIn("divisible", self.run_verify("--html", "page.html", "--dpr", "3", code=2))
        self.out.mkdir()
        path = self.out / "verification_render.png"
        self.image.save(path)
        self.assertIn("overwriting", self.run_verify("--reference", path, "--html", "page.html", code=2))

    def test_inventory_rejects_coordinates_for_a_different_viewport(self):
        path = self.root / "inventory.json"
        path.write_text(json.dumps({"reference_size": [40, 20], "regions": [
            {"items": [{"id": "small", "bbox": [0, 0, 5, 5]}]}]}), encoding="utf-8")
        self.assertIn("reference_size", self.run_verify("--inventory", path, code=2))

    def test_inventory_uses_reference_coordinates_and_escapes_labels(self):
        self.image.paste("navy", (15, 0, 20, 10))
        self.image.save(self.render)
        items = [{"id": "whole", "bbox": [0, 0, 20, 10]}, {"id": "no-box"},
                 {"id": "右侧 <button>", "bbox": [15, 0, 20, 10]}]
        path = self.root / "inventory.json"
        path.write_text(json.dumps({"regions": [{"items": items}]}), encoding="utf-8")
        report = self.run_verify("--inventory", path)
        self.assertEqual([item["diff_ratio"] for item in report["items"]], [1, 0.25])
        self.assertIn("右侧 &lt;button&gt;", (self.out / "comparison.html").read_text(encoding="utf-8"))
        items[0]["bbox"] = [0, 0, 21, 10]
        path.write_text(json.dumps({"regions": [{"items": items}]}), encoding="utf-8")
        self.assertIn("bbox", self.run_verify("--inventory", path, code=2))
