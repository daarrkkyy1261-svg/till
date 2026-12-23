"""Build the demo video from real UI screenshots plus the narration track.

Every frame is a real screenshot of the running app (no mockups); this script crops,
adds a caption bar, and times each shot to the narration. If narration is supplied, the
cut length follows the audio and the eight script sections are given durations in
proportion to their length, so each shot covers the sentence being spoken.

  python3 scripts/make_video.py --frames /workspace/frames --out /downloads/till-demo.mp4 \
      --narration /downloads/speech.wav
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

# characters per narration section, used only to apportion time
SECTION_WEIGHTS = [143, 186, 78, 139, 190, 107, 127, 130]


def load(path: Path, width: int = W) -> Image.Image:
    img = Image.open(path).convert("RGB")
    if img.width != width:
        img = img.resize((width, int(img.height * width / img.width)), Image.LANCZOS)
    return img


def fit_canvas(img: Image.Image, focus: tuple[int, int] | None = None) -> Image.Image:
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
    draw.text((36, H - CAPTION_H + 18), text, font=ImageFont.truetype(FONT, 30), fill="#f4f4f5")
    if sub:
        draw.text((36, H - CAPTION_H + 56), sub, font=ImageFont.truetype(FONT, 22), fill="#9ca3af")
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
    draw.text((80, 70), "What it gets right, and what it does not",
              font=ImageFont.truetype(SERIF, 44), fill="#14161a")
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


def audio_duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="/workspace/frames")
    ap.add_argument("--out", default="/downloads/till-demo.mp4")
    ap.add_argument("--work", default="/workspace/vid")
    ap.add_argument("--narration", default=None, help="WAV whose length drives the cut")
    ap.add_argument("--fps", type=int, default=12)
    args = ap.parse_args()

    frames_dir = Path(args.frames)
    shots = sorted(frames_dir.glob("f*.png"))
    work = Path(args.work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    if args.narration:
        total = audio_duration(args.narration)
        secs = [total * w / sum(SECTION_WEIGHTS) for w in SECTION_WEIGHTS]
    else:
        secs = [5.0, 14.0, 6.0, 9.0, 10.0, 8.0, 9.0, 6.0]

    seq: list[tuple[Image.Image, float]] = []
    # 1 — the problem
    seq.append((title_card("Till", "Receipt photos in. A reconciled ledger out. On your own machine."), secs[0]))

    # 2 and 3 — the model reads, then arithmetic checks
    per = (secs[1] + secs[2]) / max(1, len(shots))
    for i, shot in enumerate(shots):
        sub = ("Every field comes back with a confidence." if i < len(shots) - 1
               else "Then arithmetic checks every number before it reaches the ledger.")
        seq.append((caption(fit_canvas(load(shot)), "VisionPsy2-850M reads each photo on this CPU.", sub), per))

    final = frames_dir / "final.png"
    if final.exists():
        # 4 — the ledger answers four questions
        seq.append((caption(fit_canvas(load(final)),
                            "The ledger: what matched, what did not, and what looks duplicated.",
                            "Receipts without a statement line, statement lines without a receipt, "
                            "and non-purchases kept apart."), secs[3]))
        # 5 — the case that matters
        seq.append((caption(fit_canvas(load(final), focus=(560, 0)),
                            "The review queue says why, not just that.",
                            "Here arithmetic proves the total wrong: items plus tax do not reach the printed figure."),
                    secs[4]))
    corrected = frames_dir / "corrected.png"
    if corrected.exists():
        # 6 — one correction
        seq.append((caption(fit_canvas(load(corrected)), "One correction, and the receipt matches.",
                            "The corrected field is stored locally and remembered for that vendor."), secs[5]))

    # 7 — the numbers
    seq.append((numbers_card([
        ("", "ordinary receipts", "3 wrong fields of 185"),
        ("fields the model got right", "hard receipts", "dates 60%, totals 73%"),
        ("wrong fields that reached the ledger", "all 92 receipts", "zero"),
        ("fields auto-accepted at a 5% budget", "risk model", "82% at 3% error"),
    ]), secs[6]))

    # 8 — where to find it
    seq.append((title_card("github.com/daarrkkyy1261-svg/till",
                           "One command to run. One to check. No account, no key."), secs[7]))

    idx = 0
    for img, seconds in seq:
        for _ in range(max(1, int(round(seconds * args.fps)))):
            img.save(work / f"frame_{idx:05d}.png")
            idx += 1

    out = Path(args.out)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
        "-i", str(work / "frame_%05d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart",
        str(out),
    ], check=True)

    if args.narration:
        muxed = out.with_name(out.stem + "-narrated.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(out), "-i", args.narration,
            "-filter_complex", "[1:a]volume=-1.5dB,aresample=48000[a]",
            "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
            "-shortest", "-movflags", "+faststart", str(muxed),
        ], check=True)
        print(f"muxed narration -> {muxed}")

    print(f"wrote {out} ({idx} frames, {idx / args.fps:.1f}s)")


if __name__ == "__main__":
    main()
