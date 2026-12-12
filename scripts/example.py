"""Generate a disposable geometric input to exercise the user workflow."""

import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def example(dest):
    dest.mkdir(parents=True, exist_ok=False)
    im = Image.new("RGB", (1500, 1000), "#243047")
    d = ImageDraw.Draw(im)
    d.ellipse((310, 60, 1190, 940), fill="#eef2ed")
    d.ellipse((420, 170, 1080, 830), fill="#243047")
    d.ellipse((535, 285, 965, 715), fill="#fad362")
    d.ellipse((665, 400, 785, 520), fill="#243047")
    d.ellipse((1120, 120, 1230, 230), fill="#eef2ed")
    im.save(dest / "art.png")
    shutil.copyfile(Path(__file__).resolve().parents[1] / "assets/project.json", dest / "project.json")


if __name__ == "__main__":
    example(Path(sys.argv[1]))
