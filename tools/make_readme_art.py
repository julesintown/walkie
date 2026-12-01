"""Baut die Bilder fürs README aus den hochaufgelösten Walkie-Sprites.

    python tools/make_readme_art.py            # schreibt nach docs/media/

Braucht Pillow. Die Sprites in figures/walkie/ sind etwa 7,5x so groß, wie Walkie
auf dem Desktop erscheint – hier werden sie in voller Auflösung gezeigt.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "figures" / "walkie"
OUT = ROOT / "docs" / "media"

BG = (243, 239, 230)        # warmes Papier – liest sich auf hellem und dunklem GitHub
RIM = (246, 243, 236)       # Sticker-Rand
TICK_MS = 1000 / 60         # AnimData-Dauern sind 1/60-s-Ticks
ROW = 0                     # Zeile 0: Blick nach links, in allen Sets vorhanden

CLIPS = [
    ("Idle", "idle"),
    ("Walk", "walk"),
    ("Listen", "listen"),
    ("Charge", "working"),
    ("Sleep", "sleep"),
    ("SitEdge", "sit"),
]
STAGE = 200                 # Bühnenhöhe der GIFs; Motive sind ~160 px, also nie hochskaliert


def anims() -> dict[str, tuple[int, int, list[int]]]:
    out = {}
    for a in ET.parse(FIG / "AnimData.xml").getroot().iter("Anim"):
        durs = [int(d.text) for d in a.iter("Duration")]
        out[a.findtext("Name")] = (int(a.findtext("FrameWidth")), int(a.findtext("FrameHeight")), durs)
    return out


def frames(name: str, row: int) -> tuple[list[Image.Image], list[int]]:
    fw, fh, durs = anims()[name]
    sheet = Image.open(FIG / f"{name}-Anim.png").convert("RGBA")
    rows = sheet.height // fh
    row = min(row, rows - 1)
    fr = [sheet.crop((i * fw, row * fh, (i + 1) * fw, (row + 1) * fh)) for i in range(len(durs))]
    return fr, durs


def union_bbox(imgs: list[Image.Image]) -> tuple[int, int, int, int]:
    boxes = [im.getbbox() for im in imgs if im.getbbox()]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def clip(name: str, out: str, height: int = STAGE) -> None:
    fr, durs = frames(name, ROW)
    x0, y0, x1, y1 = union_bbox(fr)
    pad = 18
    scale = min(1.0, (height - 2 * pad) / (y1 - y0))
    w = int((x1 - x0) * scale) + 2 * pad
    w = max(w, height)                       # mindestens quadratisch, sonst wirkt die Reihe unruhig
    out_frames = []
    for f in fr:
        f = f.crop((x0, y0, x1, y1))
        f = f.resize((round(f.width * scale), round(f.height * scale)), Image.LANCZOS)
        bg = Image.new("RGB", (w, height), BG)
        bg.paste(f, ((w - f.width) // 2, height - pad - f.height), f)
        out_frames.append(bg)
    ms = [max(20, round(d * TICK_MS / 10) * 10) for d in durs]
    out_frames[0].save(OUT / f"{out}.gif", save_all=True, append_images=out_frames[1:],
                       duration=ms, loop=0, optimize=True, disposal=1)


def sticker(im: Image.Image, radius: int) -> Image.Image:
    """Freigestelltes Bild mit hellem, weichem Rand – steht auf hellem und dunklem Grund."""
    big = Image.new("RGBA", (im.width + 2 * radius, im.height + 2 * radius), (0, 0, 0, 0))
    big.paste(im, (radius, radius))
    edge = (big.getchannel("A").point(lambda v: 255 if v > 40 else 0)
            .filter(ImageFilter.MaxFilter(2 * radius + 1)).filter(ImageFilter.GaussianBlur(1.2)))
    out = Image.new("RGBA", big.size, RIM + (0,))
    out.putalpha(edge)
    out.alpha_composite(big)
    return out


# Einzelne Posen als Sticker fürs README: (Animation, Frame, Datei)
POSES = [("Idle", 0, "pose-idle"), ("Walk", 1, "pose-walk"), ("Listen", 6, "pose-listen"),
         ("SitEdge", 0, "pose-sit"), ("ClimbRest", 2, "pose-climb"), ("Sleep", 2, "pose-sleep")]


def poses() -> None:
    for name, i, out in POSES:
        fr, _ = frames(name, ROW)
        f = fr[min(i, len(fr) - 1)]
        sticker(f.crop(f.getbbox()), 6).save(OUT / f"{out}.png", optimize=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    poses()
    for name, out in CLIPS:
        clip(name, out)
    for p in sorted(OUT.iterdir()):
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
