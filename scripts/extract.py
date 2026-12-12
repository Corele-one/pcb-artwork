"""Source-pixel selectors in a calibrated, side-facing frame."""

import math
from pathlib import Path

import cv2 as cv
import numpy as np
from cam import EMPTY, parts, require
from PIL import Image, ImageColor, ImageOps
from shapely import union_all
from shapely.geometry import Polygon
from skimage.morphology import skeletonize


def load(path):
    with Image.open(path) as im:
        return np.array(ImageOps.exif_transpose(im).convert("RGBA"))


def kernel(r):
    n = max(1, round(r))
    return cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * n + 1, 2 * n + 1))


def select_components(m, roi):
    """A normalized probe selects whole components in the uncropped field."""
    h, w = m.shape
    x, y, X, Y = roi
    require(0 <= x < X <= 1 and 0 <= y < Y <= 1, "Invalid normalized ROI")
    _, labels = cv.connectedComponents(m.astype("uint8"))
    selected = np.unique(labels[int(y * h) : math.ceil(Y * h), int(x * w) : math.ceil(X * w)])
    return np.isin(labels, selected[selected != 0])


def trace(m, transform, tolerance_px):
    contours, tree = cv.findContours(m.astype("uint8"), cv.RETR_TREE, cv.CHAIN_APPROX_SIMPLE)
    if tree is None:
        return EMPTY
    h = tree[0]

    def coords(i):
        a = cv.approxPolyDP(contours[i], tolerance_px, True)[:, 0, :]
        if len(a) < 3:
            a = contours[i][:, 0, :]
        return transform(a)

    result = []
    for i in range(len(h)):
        depth, j = 0, h[i, 3]
        while j >= 0:
            depth, j = depth + 1, h[j, 3]
        if depth % 2:
            continue
        shell = coords(i)
        holes = []
        j = h[i, 2]
        while j >= 0:
            ring = coords(j)
            if len(ring) >= 3:
                holes.append(ring)
            j = h[j, 0]
        if len(shell) >= 3:
            p = Polygon(shell, holes)
            result.extend(parts(p if p.is_valid else p.buffer(0)))
    return union_all(result)


def blend(old, new, zone, fade):
    """Interpolate signed distances within a physical transition band."""
    require(fade > 0, "Fade must be positive")

    def distance(mask):
        return cv.distanceTransform(mask.astype("uint8"), cv.DIST_L2, cv.DIST_MASK_PRECISE)

    def signed(mask):
        return distance(mask) - distance(~mask)

    t = np.clip(distance(zone) / fade, 0, 1)
    t = t * t * (3 - 2 * t)
    return np.where(zone, (1 - t) * signed(old) + t * signed(new) > 0, old)


def thin(m, prune):
    sk = skeletonize(m).astype("uint8")
    if prune <= 0:
        return sk
    counts = cv.filter2D(sk, cv.CV_16S, np.ones((3, 3), np.uint8), borderType=cv.BORDER_CONSTANT) - sk
    for p in map(tuple, np.argwhere((counts == 1) & (sk == 1))):
        branch = [p]
        length = 0.0
        while length < prune:
            y, x = branch[-1]
            if counts[y, x] >= 3:
                for q in branch[:-1]:
                    sk[q] = 0
                break
            nxt = [
                (j, i)
                for j in range(max(0, y - 1), min(sk.shape[0], y + 2))
                for i in range(max(0, x - 1), min(sk.shape[1], x + 2))
                if sk[j, i] and (j, i) not in branch
            ]
            if len(nxt) != 1:
                break
            length += math.dist(nxt[0], branch[-1])
            branch.append(nxt[0])
    return sk


class Source:
    def __init__(self, root, side, bounds=None, long_mm=None):
        self.root = Path(root)
        self.image = load(self.root / side["image"])
        self.h, self.w = self.image.shape[:2]
        if bounds is None:
            self.ppm = max(self.h, self.w) / long_mm
            self.x, self.top = 0, self.h / self.ppm
        else:
            x, y, X, Y = bounds
            self.ppm = max(self.w / (X - x), self.h / (Y - y))
            self.x = (x + X - self.w / self.ppm) / 2
            self.top = (y + Y + self.h / self.ppm) / 2
        self.bounds = (self.x, self.top - self.h / self.ppm, self.x + self.w / self.ppm, self.top)
        self.rgb = self.image[:, :, :3].copy()
        if side.get("smooth_mm"):
            self.rgb = cv.bilateralFilter(
                self.rgb, 0, side.get("sigma_color", 30), side["smooth_mm"] * self.ppm
            )
        self.lab = cv.cvtColor(self.rgb, cv.COLOR_RGB2Lab)

    def xy(self, a):
        return np.c_[self.x + (a[:, 0] + 0.5) / self.ppm, self.top - (a[:, 1] + 0.5) / self.ppm]

    def mask(self, s):
        method = s["method"]
        L = self.lab[:, :, 0]
        alpha = self.image[:, :, 3]
        if method == "alpha":
            m = alpha >= s.get("min", 128)
        elif method == "mask":
            a = load(self.root / s["file"])
            require(a.shape == self.image.shape, "External mask must match oriented source size")
            m = (a[:, :, 0] >= 128) & (a[:, :, 3] >= 128)
        elif method == "sample":
            if "color" in s:
                c = np.uint8([[ImageColor.getrgb(s["color"])]])
                ref = cv.cvtColor(c, cv.COLOR_RGB2Lab)[0, 0]
            else:
                u, v = s["at"]
                require(0 <= u < 1 and 0 <= v < 1, "Sample outside canvas")
                ref = self.lab[int(v * self.h), int(u * self.w)]
            d = self.lab.astype(np.float32) - ref
            d[:, :, 0] *= 100 / 255
            m = np.sum(d * d, axis=2) <= s["delta"] ** 2
        elif method in ("hsv", "lab"):
            a = self.lab if method == "lab" else cv.cvtColor(self.rgb, cv.COLOR_RGB2HSV)
            m = cv.inRange(a, tuple(s["low"]), tuple(s["high"])) > 0
        elif method == "blackhat":
            r = kernel(s["radius"] * self.ppm)
            m = cv.morphologyEx(L, cv.MORPH_BLACKHAT, r) >= s["threshold"]
        elif method == "adaptive":
            n = max(1, round(s["radius"] * self.ppm))
            m = (
                cv.adaptiveThreshold(
                    L, 255, cv.ADAPTIVE_THRESH_GAUSSIAN_C, cv.THRESH_BINARY_INV, 2 * n + 1, s["offset"]
                )
                > 0
            )
        elif method == "canny":
            m = cv.Canny(L, s["low"], s["high"]) > 0
        elif method == "scharr":
            m = (
                cv.magnitude(cv.Scharr(L, cv.CV_32F, 1, 0), cv.Scharr(L, cv.CV_32F, 0, 1))
                > s["threshold"]
            )
        elif method == "blend":
            m = blend(
                self.mask(s["base"]), self.mask(s["patch"]), self.mask(s["zone"]), s["fade"] * self.ppm
            )
        elif method in ("any", "all"):
            op = np.logical_or if method == "any" else np.logical_and
            m = op.reduce([self.mask(q) for q in s["selectors"]])
        else:
            raise ValueError(f"Unknown selector {method}")
        if s.get("invert"):
            m = ~m
        if method != "mask":
            m &= alpha > 0
        for name, op in [("close", cv.MORPH_CLOSE), ("open", cv.MORPH_OPEN)]:
            if s.get(name):
                m = cv.morphologyEx(m.astype("uint8"), op, kernel(s[name] * self.ppm)) > 0
        if "roi" in s:
            m = select_components(m, s["roi"])
        if "stroke" in s:
            lines = thin(m, s.get("prune", 0) * self.ppm)
            m = cv.dilate(lines, kernel(s["stroke"] * self.ppm / 2)) > 0
        if "subtract" in s:
            m &= ~self.mask(s["subtract"])
        return m

    def geometry(self, s, tol):
        return trace(self.mask(s), self.xy, tol * self.ppm).buffer(s.get("offset_mm", 0))


def assess(path, long_mm, k=7):
    require(long_mm > 0, "Long edge must be positive")
    a = load(path)
    h, w = a.shape[:2]
    ppm = max(h, w) / long_mm
    samples = a[:, :, :3][a[:, :, 3] > 0]
    require(len(samples) > 0, "Transparent canvas")
    samples = samples[:: max(1, len(samples) // 60000)].astype("float32")
    cv.setRNGSeed(17)
    loss, _, centers = cv.kmeans(
        samples,
        min(k, len(samples)),
        None,
        (cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER, 40, 0.25),
        3,
        cv.KMEANS_PP_CENTERS,
    )
    gray = cv.cvtColor(a, cv.COLOR_RGBA2GRAY)
    cs, _ = cv.findContours((a[:, :, 3] >= 128).astype("uint8"), cv.RETR_TREE, cv.CHAIN_APPROX_SIMPLE)
    candidates = []
    for c in cs:
        per = cv.arcLength(c, True)
        if per and 4 * math.pi * cv.contourArea(c) / per**2 > 0.84:
            (x, y), r = cv.minEnclosingCircle(c)
            candidates.append([(x + 0.5) / ppm, (h - y - 0.5) / ppm, 2 * r / ppm])
    return {
        "size_px": [w, h],
        "px_per_mm": ppm,
        "palette_rgb": np.rint(centers).astype(int).tolist(),
        "rms_rgb": math.sqrt(loss / len(samples)),
        "edge_fraction": float((cv.Canny(gray, 60, 150) > 0).mean()),
        "alpha_circle_candidates_mm": candidates,
    }
