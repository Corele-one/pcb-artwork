#!/usr/bin/env python3
"""Build a new revision. Release only an unchanged, reviewed CAM set."""

import argparse
import json
import math
import shutil
import zipfile
from pathlib import Path

from cam import (
    EMPTY,
    EXT,
    LAYERS,
    SIDES,
    check_zip,
    digest,
    files,
    read,
    require,
    view,
    write_drill,
    write_layer,
)
from checks import measure, slab
from design import allocate, audit_side, profile, scene
from extract import assess
from render import render

ROOT = Path(__file__).resolve().parents[1]


def save(f, x):
    f.write_text(json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def settings(cfg):
    r = json.loads((ROOT / "assets/defaults.json").read_text(encoding="utf-8"))
    custom = cfg.get("rules", {})
    require(not custom.keys() - r.keys(), "Unknown process rule")
    if "palette" in custom:
        require(not custom["palette"].keys() - r["palette"].keys(), "Unknown preview color")
        custom = {**custom, "palette": {**r["palette"], **custom["palette"]}}
    r.update(custom)
    require(
        all(math.isfinite(v) and v > 0 for k, v in r.items() if k != "palette"), "Rules must be positive"
    )
    require(r["target_pct"] <= r["limit_pct"], "Target exceeds hard limit")
    return r


def snapshot(cfg, root, out):
    dest = out / "inputs"
    dest.mkdir()

    def walk(obj):
        if isinstance(obj, list):
            return [walk(x) for x in obj]
        if not isinstance(obj, dict):
            return obj
        result = {}
        for k, v in obj.items():
            if k == "notes":
                result[k] = v
            elif k in ("image", "file", "reference"):
                f = root / v
                p = dest / (digest(f) + f.suffix)
                shutil.copyfile(f, p)
                result[k] = str(p.relative_to(out))
            elif k == "baseline":
                folder = dest / "baseline"
                folder.mkdir()
                for e, p in files(root / v).items():
                    shutil.copyfile(p, folder / ("board." + e))
                result[k] = "inputs/baseline"
            else:
                result[k] = walk(v)
        return result

    return walk(cfg)


def build(project, out):
    cfg = json.loads(project.read_text(encoding="utf-8"))
    require(
        not set(cfg) - {"rules", "board", "front", "back", "baseline", "lock_files", "notes"},
        "Unknown project key",
    )
    r = settings(cfg)
    out.mkdir(parents=True, exist_ok=False)
    cfg = snapshot(cfg, project.parent, out)
    cfg["rules"] = r
    save(out / "project.json", cfg)
    fs = {}
    locks = set(cfg.get("lock_files", []))
    require(locks <= set(EXT), "Unknown lock")
    if "baseline" in cfg:
        require("board" not in cfg, "Baseline fixes GKO and DRL")
        base = out / cfg["baseline"]
        fs = files(base)
        board, holes, old = read(base)
        locks.update(["GKO", "DRL"])
        src = None
    else:
        require(not locks, "File locks need baseline")
        board, holes, src = profile(cfg, out, r)
        old = dict.fromkeys(LAYERS, EMPTY)
    usable = slab(board, holes)
    net = board.area - sum(math.pi * (d / 2) ** 2 for x, y, d in holes)
    scenes = {}
    for side, keys in SIDES.items():
        s = cfg.get(side, {}).copy()
        require(
            not set(s)
            - {
                "image",
                "reference",
                "smooth_mm",
                "sigma_color",
                "regions",
                "patterns",
                "locks",
                "mode",
                "edit",
                "whole_side",
            },
            "Unknown side key",
        )
        if fs:
            s["baseline"] = True
        sc = scenes[side] = scene(side, s, out, board, usable, old, src if side == "front" else None, r)
        if fs and sc["keep"]:
            locks.update(keys[1:])
            if not sc["patterns"] and not any(spec["material"] == "covered" for spec, g in sc["items"]):
                locks.add(keys[0])
    allocate(scenes, r, net)
    folder = out / "cam"
    folder.mkdir()
    wanted = {"GKO": board}
    for side, keys in SIDES.items():
        for k, g in zip(keys, scenes[side]["layers"]):
            wanted[k] = view(g, board, side)
    for e in EXT:
        p = folder / ("board." + e)
        if e in locks:
            shutil.copyfile(fs[e], p)
        elif e == "DRL":
            write_drill(p, holes)
        else:
            write_layer(p, wanted[e])
    b, h, layers = read(folder)
    report = measure(b, h, layers, r)
    require(b.equals(board) and sorted(h) == sorted(holes), "Profile or drill changed")
    hashes = {k: digest(f) for k, f in files(folder).items()}
    if all(g.is_empty for g in layers.values()):
        report["errors"].append("No artwork on either side")
    report["input_sha256"] = {
        str(f.relative_to(out)): digest(f) for f in sorted((out / "inputs").rglob("*")) if f.is_file()
    }
    report["generator_sha256"] = {f.name: digest(f) for f in sorted((ROOT / "scripts").glob("*.py"))}
    report.update(
        sha256=hashes,
        locked_sha256={k: digest(fs[k]) for k in sorted(locks)},
        config_sha256=digest(out / "project.json"),
    )
    for k in locks:
        require(hashes[k] == digest(fs[k]), k + " byte lock failed")
    for side, sc in scenes.items():
        audit_side(sc, layers, b, side, r, report)
    render(out, b, slab(b, h), layers, scenes, r, old if fs else None)
    report["previews"] = {f.name: digest(f) for f in sorted(out.glob("*.png"))}
    save(out / "report.json", report)
    print(
        json.dumps(
            {k: report[k] for k in ("net_mm2", "total_gold_mm2", "total_pct", "errors")},
            ensure_ascii=False,
        )
    )
    require(not report["errors"], "DFM failed. Inspect report.json and previews. No ZIP.")
    return report


def release(out, review):
    require(review.strip(), "Record visual review")
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    require(
        {"input_sha256", "config_sha256", "previews", "sha256", "errors", "total_pct"} <= report.keys(),
        "Outdated report. Rebuild project.json in a new directory and review again.",
    )
    require(not report["errors"], "DFM failed")
    require(digest(out / "project.json") == report["config_sha256"], "Configuration changed")
    for name, h in report["input_sha256"].items():
        require(digest(out / name) == h, "Source snapshot changed")
    for name, h in report["previews"].items():
        require(digest(out / name) == h, "Preview changed")
    folder = out / "cam"
    fs = files(folder)
    require(all(digest(p) == report["sha256"][k] for k, p in fs.items()), "CAM changed")
    b, h, layers = read(folder)
    result = measure(
        b, h, layers, settings(json.loads((out / "project.json").read_text(encoding="utf-8")))
    )
    require(
        not result["errors"] and abs(result["total_pct"] - report["total_pct"]) < 1e-8,
        "CAM recheck failed",
    )
    archive = out / "fabrication.zip"
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as z:
        for p in fs.values():
            z.write(p, p.name)
    try:
        check_zip(folder, archive, report["sha256"])
    except Exception:
        archive.unlink()
        raise
    save(
        out / "release.json",
        {"review": review, "zip_sha256": digest(archive), "crc": True, "files": report["sha256"]},
    )
    print(archive)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assess")
    a.add_argument("image", type=Path)
    a.add_argument("--long-mm", type=float, default=100)
    a = sub.add_parser("build")
    a.add_argument("project", type=Path)
    a.add_argument("out", type=Path)
    a = sub.add_parser("release")
    a.add_argument("out", type=Path)
    a.add_argument("--review", required=True)
    a = sub.add_parser("inspect")
    a.add_argument("folder", type=Path)
    if (args := p.parse_args()).cmd == "assess":
        print(json.dumps(assess(args.image, args.long_mm), indent=2))
    elif args.cmd == "build":
        build(args.project, args.out)
    elif args.cmd == "release":
        release(args.out, args.review)
    else:
        report = measure(*read(args.folder), settings({}))
        print(json.dumps(report, indent=2))
        if report["errors"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
