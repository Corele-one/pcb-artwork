"""Map colored screenshot loops to face-on mm. Output selection evidence only."""

import argparse
import json
from pathlib import Path

import cv2 as cv
import numpy as np
from cam import require
from extract import load
from PIL import Image, ImageColor, ImageDraw
from shapely.geometry import Polygon, mapping


def register(revision, side, screenshot, spec, dest):
    base = load(revision / (side + ".png"))[:, :, :3].copy()
    shot = load(screenshot)[:, :, :3].copy()
    bounds = json.loads((revision / "report.json").read_text(encoding="utf-8"))["bounds_mm"]
    x, y, X, Y = bounds
    h, w = base.shape[:2]
    scale = np.array([(X - x) / w, (Y - y) / h])
    marks = {}
    for item in spec["marks"]:
        color = np.array(ImageColor.getrgb(item["color"]), dtype=np.float32)
        m = np.sum((shot.astype(np.float32) - color) ** 2, axis=2) <= item["delta"] ** 2
        marks[item["meaning"]] = m
    require(marks and len(marks) == len(spec["marks"]), "Use unique mark meanings")
    if "anchors" in spec:
        a, b = np.asarray(spec["anchors"], np.float32).transpose(1, 0, 2)
        minimum = 3
    else:
        exclude = cv.dilate(
            np.logical_or.reduce(list(marks.values())).astype("uint8"), np.ones((7, 7), np.uint8)
        )
        sift = cv.SIFT_create(nfeatures=9000)
        p, u = sift.detectAndCompute(cv.cvtColor(shot, cv.COLOR_RGB2GRAY), 255 * (1 - exclude))
        q, v = sift.detectAndCompute(cv.cvtColor(base, cv.COLOR_RGB2GRAY), None)
        require(u is not None and v is not None and len(v) > 1, "Add matching landmarks")
        good = [m for m, n in cv.BFMatcher().knnMatch(u, v, k=2) if m.distance < 0.72 * n.distance]
        a = np.array([p[m.queryIdx].pt for m in good], np.float32)
        b = np.array([q[m.trainIdx].pt for m in good], np.float32)
        minimum = 8
    require(len(a) >= minimum, "Insufficient landmarks")
    M, keep = cv.estimateAffinePartial2D(a.copy(), b.copy(), method=cv.RANSAC, ransacReprojThreshold=3.0)
    require(M is not None and keep.sum() >= minimum and keep.mean() >= 0.4, "Unreliable registration")
    err = np.linalg.norm((a @ M[:, :2].T + M[:, 2] - b) * scale, axis=1)[keep.ravel() > 0]
    require(np.median(err) <= spec.get("max_error_mm", 0.10), "Excess registration error")
    result = {
        "inliers": int(keep.sum()),
        "median_mm": float(np.median(err)),
        "matrix": M.tolist(),
        "side": side,
        "selections": [],
    }
    im = Image.fromarray(base)
    draw = ImageDraw.Draw(im)
    for item in spec["marks"]:
        name = item["meaning"]
        m = cv.morphologyEx(marks[name].astype("uint8"), cv.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        cs, tree = cv.findContours(m, cv.RETR_CCOMP, cv.CHAIN_APPROX_SIMPLE)
        for i, c in enumerate(cs):
            if tree[0, i, 3] < 0 or len(c) < 3:
                continue
            a = cv.approxPolyDP(c, 0.6, True)[:, 0, :] @ M[:, :2].T + M[:, 2]
            if len(a) < 3:
                continue
            g = Polygon(np.array([x, Y]) + a * scale * [1, -1])
            if g.is_valid and g.area >= spec.get("min_area_mm2", 0.2):
                result["selections"].append({"meaning": name, "geometry": mapping(g)})
                draw.line([tuple(p) for p in a] + [tuple(a[0])], fill=item["color"], width=3)
                draw.text(tuple(a.mean(0)), str(len(result["selections"])), fill="white")
    require(result["selections"], "No closed mark loops")
    dest.mkdir(parents=True, exist_ok=False)
    im.save(dest / "overlay.png")
    (dest / "selections.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("revision", type=Path)
    p.add_argument("side", choices=["front", "back"])
    p.add_argument("screenshot", type=Path)
    p.add_argument("spec", type=Path)
    p.add_argument("dest", type=Path)
    a = p.parse_args()
    register(a.revision, a.side, a.screenshot, json.loads(a.spec.read_text(encoding="utf-8")), a.dest)
