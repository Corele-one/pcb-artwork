"""Metric region CAM. The physical frame is always the top manufacturing view."""

import hashlib
import itertools
import warnings
import zipfile

import numpy as np
from gerbonara import ExcellonFile, GerberFile
from gerbonara.graphic_objects import Flash, Line, Region
from shapely import set_precision, union_all
from shapely.affinity import scale
from shapely.geometry import GeometryCollection, Polygon

SIDES = {"front": ("GTL", "GTS", "GTO"), "back": ("GBL", "GBS", "GBO")}
LAYERS = SIDES["front"] + SIDES["back"]
EXT = LAYERS + ("GKO", "DRL")
GRID = 0.00001
EMPTY = GeometryCollection()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parts(g):
    if g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [p for child in getattr(g, "geoms", ()) for p in parts(child)]


def snap(g):
    return set_precision(set_precision(g, GRID), 0)


def ordered(g):
    return sorted(parts(g), key=lambda p: -Polygon(p.exterior).area)


def view(g, board, side):
    x, _, X, _ = board.bounds
    return g if side == "front" else scale(g, xfact=-1, origin=((x + X) / 2, 0))


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def files(folder):
    result = {}
    for e in EXT:
        candidates = [p for p in folder.iterdir() if p.is_file() and p.suffix.upper() == "." + e]
        require(len(candidates) == 1, f"Need exactly one {e} in {folder}")
        result[e] = candidates[0]
    return result


def path_commands(ring):
    a = np.rint(np.asarray(ring.coords) * 100000).astype("int64")
    require(len(a) >= 4 and np.array_equal(a[0], a[-1]), "Open or tiny CAM ring")
    require(abs(a).max() < 10**9, "Coordinate exceeds Gerber 4.5 format")
    return [f"X{x}Y{y}D{1 if i else 2:02d}*" for i, (x, y) in enumerate(a)]


def write_layer(f, g):
    outline = f.suffix.upper() == ".GKO"
    out = [
        f"G04 PCB artwork {f.suffix[1:]}*",
        "%FSLAX45Y45*%",
        "%MOMM*%",
        "%ADD10C,0.05000*%",
        "%LPD*%",
        "G01*",
        "D10*",
    ]
    for p in ordered(snap(g)):
        for i, ring in enumerate([p.exterior, *p.interiors]):
            path = path_commands(ring)
            if outline:
                out.extend(path)
            else:
                out.extend(["%LPC*%" if i else "%LPD*%", "G36*", *path, "G37*"])
    f.write_text("\n".join(out + ["M02*", ""]), encoding="ascii")


def write_drill(f, holes):
    out = ["M48", "; #@! TF.FileFunction,NonPlated,1,2,NPTH", ";TYPE=NON_PLATED", "METRIC,LZ", "G90"]
    tools = {d: i + 1 for i, d in enumerate(sorted({d for x, y, d in holes}))}
    out.extend(f"T{i:02}C{d:.5f}" for d, i in tools.items())
    out.append("%")
    for x, y, d in holes:
        out.extend([f"T{tools[d]:02}", f"X{x:.5f}Y{y:.5f}"])
    f.write_text("\n".join(out + ["M30", ""]), encoding="ascii")


def objects(f):
    require(f.read_text(encoding="ascii").rstrip().endswith("M02*"), f"Incomplete {f}")
    for o in GerberFile.open(f).objects:
        require(str(o.unit) == "mm", "Only metric CAM supported")
        yield o


def read_layer(f):
    g = EMPTY
    for dark, group in itertools.groupby(objects(f), key=lambda o: o.polarity_dark):
        batch = []
        for o in group:
            require(
                isinstance(o, Region) and not any(o.arc_centers),
                f"Expected linear filled regions in {f}",
            )
            require(o.outline[0] == o.outline[-1], "Open region")
            p = Polygon(o.outline)
            require(p.is_valid and p.area > 0, f"Invalid region in {f}")
            batch.append(p)
        block = union_all(batch)
        g = g.union(block) if dark else g.difference(block)
    return g


def read_profile(f):
    rings, path = [], []
    for o in objects(f):
        require(isinstance(o, Line) and o.polarity_dark, "Need dark linear GKO centerlines")
        if not path:
            path.append(o.p1)
        require(path[-1] == o.p1, "GKO discontinuity")
        path.append(o.p2)
        if path[-1] == path[0]:
            rings.append(Polygon(path))
            path = []
    require(
        not path and rings and all(p.is_valid and p.area > 0 for p in rings), "Open or invalid outline"
    )
    rings.sort(key=lambda p: -p.area)
    b = Polygon(rings[0].exterior, [p.exterior for p in rings[1:]])
    require(b.is_valid, "Unsupported disconnected profile or invalid cutout")
    return b


def read(folder):
    fs = files(folder)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        b = read_profile(fs["GKO"])
        holes = []
        require(fs["DRL"].read_text().rstrip().endswith("M30"), "Incomplete drill file")
        for o in ExcellonFile.open(fs["DRL"]).objects:
            require(
                isinstance(o, Flash) and str(o.unit) == "mm" and o.plated is False,
                "Expected metric NPTH hits",
            )
            holes.append((o.x, o.y, o.tool.diameter))
        return b, holes, {k: read_layer(fs[k]) for k in LAYERS}


def check_zip(folder, archive, expected):
    fs = files(folder)
    with zipfile.ZipFile(archive) as z:
        require(
            z.testzip() is None and sorted(z.namelist()) == sorted(p.name for p in fs.values()),
            "ZIP CRC or manifest",
        )
        for k, p in fs.items():
            require(z.read(p.name) == p.read_bytes() and digest(p) == expected[k], f"Changed {k}")
