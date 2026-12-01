"""Baut die Bilder fürs README aus den hochaufgelösten Walkie-Sprites.

    python tools/make_readme_art.py            # schreibt nach docs/media/

Braucht Pillow. Die Sprites in figures/walkie/ sind etwa 7,5x so groß, wie Walkie
auf dem Desktop erscheint – hier werden sie in voller Auflösung gezeigt.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "figures" / "walkie"
OUT = ROOT / "docs" / "media"

BG = (243, 239, 230)        # warmes Papier – liest sich auf hellem und dunklem GitHub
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


def card(size: tuple[int, int], radius: int = 28) -> Image.Image:
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=BG + (255,))
    return im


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


def cast() -> None:
    """Eine Reihe Standbilder: wer Walkie ist, auf einen Blick."""
    picks = [("Idle", 0), ("Walk", 1), ("Listen", 6), ("SitEdge", 0),
             ("Charge", 4), ("ClimbRest", 2), ("Sleep", 2)]
    pad, gap = 28, 26
    tiles = []
    for name, i in picks:
        fr, _ = frames(name, ROW)
        f = fr[min(i, len(fr) - 1)]
        tiles.append(f.crop(f.getbbox()))   # Originalgröße, keine Skalierung
    h = max(t.height for t in tiles) + 2 * pad
    w = sum(t.width for t in tiles) + gap * (len(tiles) - 1) + 2 * pad
    im = card((w, h), 36)
    x = pad
    for t in tiles:
        im.paste(t, (x, h - pad - t.height), t)
        x += t.width + gap
    im.save(OUT / "cast.png", optimize=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cast()
    for name, out in CLIPS:
        clip(name, out)
    for p in sorted(OUT.iterdir()):
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
