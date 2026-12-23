"""Build the demo video from real UI screenshots.

Every frame is a real screenshot of the running app (no mockups); this script only crops,
adds a caption bar, and holds each shot for a few seconds. Narration is added separately.

  python3 scripts/make_video.py --frames /workspace/frames --out /downloads/till-demo.mp4
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
FONT_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
W, H = 1440, 810
CAPTION_H = 96


def load(path: Path, width: int = W) -> Image.Image:
    img = Image.open(path).convert("RGB")
    if img.width != width:
        img = img.resize((width, int(img.height * width / img.width)), Image.LANCZOS)
    return img


def fit_canvas(img: Image.Image, focus: tuple[int, int] | None = None) -> Image.Image:
    """Crop/scroll the tall page screenshot into a 16:9 canvas."""
    canvas = Image.new("RGB", (W, H - CAPTION_H), "white")
    if img.height <= H - CAPTION_H:
        canvas.paste(img, (0, 0))
        return canvas
    top = focus[1] if focus else 0
    top = max(0, min(top, img.height - (H - CAPTION_H)))
    canvas.paste(img.crop((0, top, min(W, img.width), top + (H - CAPTION_H))), (0, 0))
    return canvas


def caption(img: Image.Image, text: str, sub: str = "") -> Image.Image:
    out = Image.new("RGB", (W, H), "#0d0f12")
    out.paste(img, (0, 0))
    draw = ImageDraw.Draw(out)
    draw.rectangle([0, H - CAPTION_H, W, H], fill="#0d0f12")
    f = ImageFont.truetype(FONT, 30)
    fs = ImageFont.truetype(FONT, 22)
    draw.text((36, H - CAPTION_H + 18), text, font=f, fill="#f4f4f5")
    if sub:
        draw.text((36, H - CAPTION_H + 56), sub, font=fs, fill="#9ca3af")
    return out


def title_card(headline: str, sub: str) -> Image.Image:
    img = Image.new("RGB", (W, H), "#fbfaf7")
    draw = ImageDraw.Draw(img)
    draw.text((80, 250), headline, font=ImageFont.truetype(SERIF, 74), fill="#14161a")
    draw.text((80, 360), sub, font=ImageFont.truetype(FONT, 30), fill="#4b5563")
    draw.line([(80, 430), (300, 430)], fill="#0f5c4b", width=6)
    return img


def numbers_card(rows: list[tuple[str, str, str]]) -> Image.Image:
    img = Image.new("RGB", (W, H), "#fbfaf7")
    draw = ImageDraw.Draw(img)
    draw.text((80, 70), "What it gets right, and what it does not", font=ImageFont.truetype(SERIF, 44), fill="#14161a")
    y = 180
    head = ImageFont.truetype(FONT_B, 24)
    body = ImageFont.truetype(FONT, 24)
    for i, (a, b, c) in enumerate(rows):
        draw.text((80, y), a, font=head if i == 0 else body, fill="#14161a")
        draw.text((620, y), b, font=head if i == 0 else body, fill="#14161a")
        draw.text((980, y), c, font=head if i == 0 else body, fill="#0f5c4b" if i else "#14161a")
        y += 56
        if i == 0:
            draw.line([(80, y - 14), (1360, y - 14)], fill="#e5e7eb", width=2)
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="/workspace/frames")
    ap.add_argument("--out", default="/downloads/till-demo.mp4")
    ap.add_argument("--work", default="/workspace/vid")
    args = ap.parse_args()

    frames_dir = Path(args.frames)
    shots = sorted(frames_dir.glob("f*.png"))
    work = Path(args.work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    seq: list[tuple[Image.Image, float]] = []
    seq.append((title_card("Till", "Receipt photos in. A reconciled ledger out. On your own machine."), 4.0))

    # the run: time-lapse through the captured states
    for shot in shots:
        seq.append((caption(fit_canvas(load(shot)), "VisionPsy2-850M reads each photo on this CPU.",
                     "Every field comes back with a confidence, and every number is checked by arithmetic."), 2.2))

    final = frames_dir / "final.png"
    if final.exists():
        seq.append((caption(fit_canvas(load(final)), "The ledger: what matched, what did not, and what looks duplicated.",
                     "Receipts without a statement line, statement lines without a receipt, and non-purchases kept apart."), 5.0))
        seq.append((caption(fit_canvas(load(final), focus=(560, 0)), "The review queue says why, not just that.",
                     "Here arithmetic proves the total wrong: items plus tax do not reach the printed figure."), 5.5))
    corrected = frames_dir / "corrected.png"
    if corrected.exists():
        seq.append((caption(fit_canvas(load(corrected)), "One correction, and the receipt matches.",
                     "The corrected field is stored locally and remembered for that vendor."), 5.0))

    seq.append((numbers_card([
        ("", "ordinary receipts", "3 wrong fields of 185"),
        ("fields the model got right", "hard receipts", "dates 60%, totals 73%"),
        ("wrong fields that reached the ledger", "all 92 receipts", "zero"),
        ("fields auto-accepted at a 5% budget", "risk model", "82% at 3% error"),
    ]), 6.0))
    seq.append((title_card("github.com/daarrkkyy1261-svg/till", "One command to run. One to check. No account, no key."), 4.0))

    idx = 0
    fps = 12
    for img, seconds in seq:
        n = max(1, int(round(seconds * fps)))
        for _ in range(n):
            img.save(work / f"frame_{idx:05d}.png")
            idx += 1

    out = Path(args.out)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps),
        "-i", str(work / "frame_%05d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart",
        str(out),
    ], check=True)
    print(f"wrote {out} ({idx} frames, {idx / fps:.1f}s)")


if __name__ == "__main__":
    main()
