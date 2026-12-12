"""Synthetic geometry, image, revision and archive integration tests."""

import contextlib
import io
import json
import math
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from cam import (
    EMPTY,
    LAYERS,
    check_zip,
    files,
    read,
    read_layer,
    read_profile,
    view,
    write_layer,
)
from checks import measure, rule_checks
from example import example
from extract import Source, blend, select_components, trace
from patterns import covered_copper_mask
from pcb import build, release, save, settings
from PIL import Image, ImageDraw
from register import register
from render import raster
from shapely import union_all
from shapely.geometry import Point, box, mapping


def polygon(g):
    return {"geometry": mapping(g)}


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        example(self.root / "demo")
        self.project = self.root / "demo/project.json"
        self.cfg = json.loads(self.project.read_text(encoding="utf-8"))
        self.cfg["rules"] = {"ppm": 12}
        self.cfg["back"] = {}

    def run_build(self, cfg, name="v1"):
        save(self.project, cfg)
        path = self.root / name
        with contextlib.redirect_stdout(io.StringIO()):
            result = build(self.project, path)
        return path, result

    def test_nested_holes(self):
        g = box(0, 0, 16, 16)
        for n in range(1, 7):
            g = g.symmetric_difference(box(n, n, 16 - n, 16 - n))
        f = self.root / "nested.GTS"
        write_layer(f, g)
        a = read_layer(f)
        self.assertTrue(a.equals(g))
        m = raster(a, (0, 0, 16, 16), 10)
        self.assertEqual([m.getpixel((i * 10 + 5, 80)) for i in range(7)], [255, 0, 255, 0, 255, 0, 255])

    def test_roi_width(self):
        y, x = np.mgrid[:100, :400]
        m = (np.abs(y - 50 - 10 * np.sin(x / 46)) < (3 + x * 0.04)) & (x > 8) & (x < 390)
        result = select_components(m, [0.48, 0.3, 0.52, 0.7])
        self.assertTrue(np.array_equal(result, m))
        g = trace(result, lambda a: a / 10, 0.5)
        self.assertGreater(
            g.intersection(box(32, 0, 34, 10)).area, 2 * g.intersection(box(2, 0, 4, 10)).area
        )

    def test_selectors(self):
        s = Source(self.project.parent, self.cfg["front"], long_mm=60)
        for item in [
            {"method": "blackhat", "radius": 3, "threshold": 20},
            {"method": "canny", "low": 30, "high": 90, "stroke": 0.3, "prune": 0.3},
            {"method": "scharr", "threshold": 200},
            {"method": "adaptive", "radius": 0.6, "offset": 5},
            {"method": "hsv", "low": [0, 0, 200], "high": [179, 255, 255]},
        ]:
            self.assertTrue(s.mask(item).any(), item)

    def test_board_and_back(self):
        im = Image.new("RGBA", (1500, 1000))
        draw = ImageDraw.Draw(im)
        draw.polygon([(20, 20), (1200, 20), (1480, 300), (1480, 980), (20, 980)], fill="navy")
        draw.rectangle((200, 200, 300, 300), fill="orange")
        im.save(self.project.parent / "shape.png")
        c = self.cfg
        c["board"] = {
            "long_mm": 60,
            "outline": {"method": "alpha"},
            "holes": [[5, 7, 2], [25, 5, 3]],
            "cutouts": [polygon(box(16, 25, 18, 30))],
        }
        c["front"] = {
            "image": "shape.png",
            "regions": [
                {
                    "name": "medal",
                    "material": "gold",
                    "select": {"method": "sample", "at": [0.17, 0.24], "delta": 5},
                }
            ],
        }
        # Counter-shaped letter and intentionally asymmetric bottom gold.
        letter = box(10, 8, 19, 24).difference(box(12, 11, 17, 21))
        c["back"] = {
            "regions": [
                {"name": "letter", "material": "silk", "select": polygon(letter)},
                {"name": "pin", "material": "gold", "select": polygon(box(32, 10, 36, 13))},
            ]
        }
        dest, report = self.run_build(c)
        b, h, l = read(dest / "cam")
        self.assertEqual(len(b.interiors), 1)
        self.assertAlmostEqual(report["net_mm2"], b.area - math.pi * 3.25)
        self.assertAlmostEqual(
            report["total_pct"], 100 * (l["GTS"].area + l["GBS"].area) / report["net_mm2"]
        )
        self.assertAlmostEqual(view(l["GBS"], b, "back").centroid.x, 34, places=4)
        self.assertFalse(view(l["GBO"], b, "back").covers(Point(14, 14)))
        self.assertEqual(report["back"]["silk"]["interiors"], 1)
        self.assertEqual(len(h), 2)

    def test_constraints(self):
        r = settings({})
        b = box(0, 0, 100, 100)
        layers = dict.fromkeys(LAYERS, EMPTY)
        layers["GTS"] = layers["GTL"] = box(1, 1, 21, 51)
        layers["GBS"] = layers["GBL"] = box(1, 1, 21, 52)
        data = measure(b, [], layers, r)
        self.assertAlmostEqual(data["total_pct"], 20.2)
        self.assertIn("Hard gold limit", data["errors"])
        self.assertIn("Board size", measure(box(0, 0, 101, 99), [], layers, r)["errors"])
        layers["GTL"] = EMPTY
        self.assertIn("front unsupported opening", measure(b, [], layers, r)["errors"])
        with self.assertRaises(ValueError):
            measure(b, [(2, 2, 4)], layers, r)

    def test_width_and_notch(self):
        self.assertTrue(rule_checks(box(0, 0, 0.149, 3), 0.15, 0.15)["width_errors"])
        self.assertFalse(rule_checks(box(0, 0, 0.15, 3), 0.15, 0.15)["width_errors"])
        self.assertTrue(
            rule_checks(box(0, 0, 3, 3).difference(box(0.5, 1, 0.63, 4)), 0.15, 0.15)["space_errors"]
        )
        self.assertTrue(
            rule_checks(union_all([box(0, 0, 1, 1), box(1.14, 0, 3, 1)]), 0.15, 0.15)[
                "separate_gap_errors"
            ]
        )

    def test_budget_and_clearance(self):
        c = self.cfg
        c["front"]["regions"] += [
            {
                "name": "panel",
                "material": "gold",
                "priority": 5,
                "select": polygon(box(4, 4, 56, 36)),
                "fallback": "silk",
            }
        ]
        _dest, data = self.run_build(c)
        self.assertEqual(data["front"]["budget_changes"], {"panel": "silk"})
        self.assertGreaterEqual(data["front"]["silk_to_opening_mm"], 0.15)
        self.assertGreater(data["front"]["region_gold_mm2"]["焦点"], 200)
        self.assertEqual(data["front"]["region_gold_mm2"]["panel"], 0)
        c["front"]["regions"][-1]["required"] = True
        with self.assertRaisesRegex(ValueError, "DFM"):
            self.run_build(c, "blocked")
        self.assertFalse((self.root / "blocked/fabrication.zip").exists())

    def test_revision(self):
        dest, data = self.run_build(self.cfg)
        c = {
            "baseline": str(dest / "cam"),
            "front": {
                "patterns": [{"kind": "rays"}],
                "regions": [
                    {"name": "guard", "material": "protect", "select": polygon(box(8, 7, 52, 33))}
                ],
            },
        }
        rev, updated = self.run_build(c, "v2")
        self.assertEqual(len(updated["locked_sha256"]), 7)
        self.assertAlmostEqual(updated["total_pct"], data["total_pct"])
        self.assertGreater(updated["front"]["pattern_mm2"], 1)
        self.assertGreaterEqual(updated["front"]["pattern_to_openings_mm"], 0.30)
        self.assertTrue((rev / "front-diff.png").exists())
        c["front"] = {
            "mode": "replace",
            "edit": polygon(box(1, 1, 10, 10)),
            "locks": [polygon(box(4, 4, 7, 7))],
            "regions": [{"name": "patch", "material": "silk", "select": polygon(box(3, 3, 8, 8))}],
        }
        rev2, d = self.run_build(c, "v3")
        self.assertEqual(sum(d["front"]["lock_xor_mm2"].values()), 0)
        a = read(rev2 / "cam")[2]["GTO"]
        self.assertFalse(a.contains(Point(5, 5)))
        self.assertTrue(a.contains(Point(3.5, 3.5)))
        c["lock_files"] = ["GTO"]
        with self.assertRaisesRegex(ValueError, "DFM"):
            self.run_build(c, "v4")

    def test_zip_and_snapshot(self):
        dest, report = self.run_build(self.cfg)
        with contextlib.redirect_stdout(io.StringIO()):
            release(dest, "synthetic integration test")
            copy = build(dest / "project.json", self.root / "replay")
        self.assertEqual(report["sha256"], copy["sha256"])
        with self.assertRaises(FileExistsError):
            build(dest / "project.json", dest)
        archive = dest / "fabrication.zip"
        check_zip(dest / "cam", archive, report["sha256"])
        with zipfile.ZipFile(archive, "a") as z:
            z.writestr("extra", "wrong")
        with self.assertRaises(ValueError):
            check_zip(dest / "cam", archive, report["sha256"])
        p = files(self.root / "replay/cam")["GTL"]
        p.write_bytes(p.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "CAM changed"):
            release(self.root / "replay", "tampered")

    def test_bad_outline(self):
        f = self.root / "profile.GKO"
        write_layer(f, box(0, 0, 20, 20))
        lines = f.read_text(encoding="utf-8").splitlines()
        del lines[-2]
        f.write_text("\n".join(lines) + "\n")
        with self.assertRaisesRegex(ValueError, "Open"):
            read_profile(f)

    def test_patterns(self):
        for kind in ("rays", "rings", "clouds", "waves", "meander", "dots", "circuit"):
            g = covered_copper_mask(
                box(0, 0, 12, 12), [{"kind": kind}], EMPTY, EMPTY, EMPTY, EMPTY, EMPTY, settings({})
            )
            self.assertGreater(g.area, 0, kind)
            self.assertFalse(any(rule_checks(g, 0.15, 0.15).values()), kind)

    def test_sift(self):
        dest = self.root / "ref"
        dest.mkdir()
        save(dest / "report.json", {"bounds_mm": [0, 0, 60, 40]})
        im = Image.new("RGB", (900, 600), "#782912")
        draw = ImageDraw.Draw(im)
        rng = np.random.default_rng(31)
        for i in range(150):
            x, y = rng.integers(0, 880), rng.integers(0, 580)
            draw.rectangle((x, y, x + rng.integers(4, 40), y + rng.integers(4, 30)), fill="white")
        im.save(dest / "front.png")
        draw.ellipse((310, 150, 395, 240), outline="#00ff00", width=4)
        shot = self.root / "shot.png"
        im.crop((60, 30, 840, 590)).save(shot)
        result = register(
            dest,
            "front",
            shot,
            {"marks": [{"color": "#00ff00", "delta": 12, "meaning": "keep"}]},
            self.root / "auto",
        )
        self.assertEqual(len(result["selections"]), 1)
        self.assertAlmostEqual(result["matrix"][0][2], 60, delta=0.2)

    def test_blend(self):
        y, x = np.mgrid[:50, :150]
        old = np.abs(y - 20) < 6
        new = np.abs(y - 24) < 6
        zone = (x >= 30) & (x < 120)
        merged = blend(old, new, zone, 20)
        self.assertTrue(np.array_equal(old[~zone], merged[~zone]))
        self.assertTrue(np.array_equal(new[:, 60], merged[:, 60]))
        self.assertLessEqual(np.abs(np.diff(np.argmax(merged, axis=0))).max(), 1)

    def test_source_and_preview_integrity(self):
        self.cfg["front"]["reference"] = "art.png"
        dest, _ = self.run_build(self.cfg)
        self.assertTrue((dest / "front-reference.png").exists())
        f = dest / "front.png"
        f.write_bytes(f.read_bytes() + b"X")
        with self.assertRaisesRegex(ValueError, "Preview changed"):
            release(dest, "changed preview")
        next((dest / "inputs").glob("*.png")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Source snapshot"):
            release(dest, "changed source")

    def test_registration(self):
        dest, _report = self.run_build(self.cfg)
        with Image.open(dest / "front.png") as base:
            im = base.resize((360, 240))
        ImageDraw.Draw(im).ellipse((160, 100, 200, 140), outline="#00ff00", width=3)
        shot = self.root / "shot.png"
        im.save(shot)
        spec = {
            "marks": [{"color": "#00ff00", "delta": 10, "meaning": "protect"}],
            "anchors": [[[0, 0], [0, 0]], [[360, 0], [720, 0]], [[0, 240], [0, 480]]],
        }
        a = register(dest, "front", shot, spec, self.root / "marks")
        self.assertEqual(len(a["selections"]), 1)
        from shapely.geometry import shape

        self.assertLess(shape(a["selections"][0]["geometry"]).centroid.distance(Point(30, 20)), 0.2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
