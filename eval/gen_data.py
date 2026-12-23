"""Synthetic receipt + statement generator.

Why synthetic: every field, including line items, has exact ground truth, and the
hard cases (skew, blur, fade, crease, shadow, crop, low resolution, multi-currency,
ambiguous dates) can be produced on demand with a fixed seed. No real person's
receipt data is involved. The published evaluation also includes a sample of real
scanned receipts (SROIE) for the fields that dataset annotates.

Run:  python3 eval/gen_data.py --out data/synthetic --count 36 --seed 7
"""

from __future__ import annotations

import argparse
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_DIR = "/usr/share/fonts/truetype/liberation"
MONO = f"{FONT_DIR}/LiberationMono-Regular.ttf"
MONO_B = f"{FONT_DIR}/LiberationMono-Bold.ttf"
SANS = f"{FONT_DIR}/LiberationSans-Regular.ttf"
SANS_B = f"{FONT_DIR}/LiberationSans-Bold.ttf"

CURRENCY_SYMBOL = {"INR": "Rs", "USD": "$", "EUR": "EUR", "MYR": "RM", "GBP": "GBP"}


@dataclass
class Vendor:
    name: str
    lines: list[str]
    tax_rate: float
    currency: str
    font: str
    width: int
    items: list[tuple[str, float]]
    footer: list[str]


VENDORS = [
    Vendor("GREENLEAF GROCERS", ["12 Market Street", "Bengaluru 560001", "GSTIN 29ABCDE1234F1Z5"],
           0.05, "INR", MONO, 760,
           [("ARABICA COFFEE BEANS 500G", 649.0), ("OAT MILK 1L", 285.0), ("SOURDOUGH LOAF", 220.0),
            ("FREE RANGE EGGS 6S", 145.0), ("BANANAS 1KG", 68.0), ("GREEK YOGHURT 400G", 210.0),
            ("ALMOND BUTTER 250G", 495.0), ("BASIL PESTO 190G", 320.0)],
           ["THANK YOU  PLEASE VISIT AGAIN"]),
    Vendor("SRI LAKSHMI PROVISIONS", ["44 Gandhi Bazaar Road", "Bengaluru 560004", "FSSAI 11223344556677"],
           0.05, "INR", MONO, 720,
           [("BASMATI RICE 5KG", 899.0), ("TOOR DAL 1KG", 178.5), ("SUNFLOWER OIL 1L", 152.0),
            ("MASALA TEA 250G", 240.0), ("ATTA 10KG", 545.0), ("SUGAR 1KG", 52.0),
            ("ROCK SALT 1KG", 28.0), ("TURMERIC 100G", 44.0), ("COCONUT OIL 500ML", 285.0)],
           ["GOODS ONCE SOLD ARE NOT RETURNABLE"]),
    Vendor("HARDWARE HOUSE", ["Plot 7, Industrial Layout", "Hosur Road, Bengaluru", "Ph 080-4455 6677"],
           0.18, "INR", MONO, 820,
           [("WOOD SCREWS 4X40 100PCS", 240.0), ("DRILL BIT SET 8PC", 640.0), ("SANDPAPER 120 GRIT", 45.0),
            ("MASKING TAPE 24MM", 90.0), ("WOOD GLUE 250ML", 310.0), ("HINGE 4IN STAINLESS", 175.0),
            ("PLASTIC PLUGS 50PCS", 60.0)],
           ["WARRANTY AS PER MANUFACTURER"]),
    Vendor("BLUE TOKAI CAFE", ["7 Church Street", "Bengaluru 560001", "GST 29AABCT1332L1ZU"],
           0.05, "INR", MONO, 560,
           [("CAPPUCCINO", 180.0), ("CROISSANT", 140.0), ("COLD BREW 350ML", 220.0),
            ("CHICKEN SANDWICH", 320.0), ("BROWNIE", 160.0)],
           ["SERVICE CHARGE NOT APPLICABLE"]),
    Vendor("NORTHWIND PHARMACY", ["2nd Cross, Jayanagar", "Bengaluru 560041", "DL No KA-B-1122"],
           0.12, "INR", MONO, 700,
           [("PARACETAMOL 500MG 15S", 45.0), ("VITAMIN D3 60S", 340.0), ("SURGICAL MASK 50S", 275.0),
            ("ANTISEPTIC CREAM 20G", 130.0), ("DIGITAL THERMOMETER", 420.0)],
           ["CONSULT YOUR PHYSICIAN BEFORE USE"]),
    Vendor("AMAZON MARKETPLACE", ["Order 404-7721-9930", "Sold by: RK Retail", "Bengaluru 560103"],
           0.18, "INR", SANS, 780,
           [("USB-C CABLE 2M", 399.0), ("LAPTOP STAND ALUMINIUM", 1899.0), ("MOUSE PAD XL", 449.0),
            ("HDMI ADAPTER 4K", 799.0), ("CABLE TIES 100PCS", 149.0)],
           ["GST INVOICE  CUSTOMER COPY"]),
    Vendor("TRAVELPORT AIRWAYS", ["PNR QX7T9M", "Booking ref 8841", "Kempegowda Intl - Terminal 2"],
           0.05, "INR", SANS, 800,
           [("BAGGAGE FEE 23KG", 1200.0), ("SEAT SELECTION", 450.0), ("MEAL VEG", 350.0)],
           ["CABIN BAGGAGE 7KG  CHECKED 15KG"]),
    Vendor("HOTEL CASA VERDE", ["Rua das Flores 22", "Lisboa 1200-192", "NIF 501442600"],
           0.23, "EUR", MONO, 740,
           [("ROOM 412 1 NIGHT", 138.0), ("BREAKFAST BUFFET", 18.5), ("CITY TAX", 4.0),
            ("MINIBAR WATER", 3.5)],
           ["OBRIGADO  MERCI  THANK YOU"]),
    Vendor("PAPER TRAIL BOOKS", ["9 Lavelle Road", "Bengaluru 560001", "GSTIN 29AAECP1234K1Z2"],
           0.05, "INR", MONO, 640,
           [("DESIGNING DATA INTENSIVE APPS", 1250.0), ("THE PRAGMATIC PROGRAMMER", 890.0),
            ("NOTEBOOK A5 DOT GRID", 320.0)],
           ["EXCHANGE WITHIN 7 DAYS WITH BILL"]),
    Vendor("QUICKMART EXPRESS", ["Shop 3, 100 Feet Road", "Indiranagar, Bengaluru", "Ph 080-2299 3311"],
           0.05, "INR", MONO, 600,
           [("MILK 500ML", 34.0), ("BREAD WHOLE WHEAT", 55.0), ("BISCUITS 200G", 45.0),
            ("BATTERIES AA 4S", 120.0), ("HAND WASH 200ML", 99.0)],
           ["KEEP THE BILL FOR EXCHANGE"]),
]

DEGRADATIONS = [
    "clean", "clean", "skew", "blur", "fade", "low_contrast", "shadow", "crease",
    "crop", "low_res", "skew_blur",
]

# The hard tier exists because the model turned out to be good at the ordinary tier: with only two
# wrong fields in 185 there is no error signal to calibrate against. These cases are the ones a real
# shoebox contains: a receipt photographed sideways, one folded over a staple, one held under a lamp,
# one so faded the print is barely there, one with the total torn off.
DEGRADATIONS_HARD = [
    "severe_blur", "heavy_fade", "fold", "occlusion", "rotated", "tiny", "no_total",
    "severe_blur", "heavy_fade", "fold", "occlusion", "rotated", "tiny", "no_total",
]


def _mangle(name: str, rnd: random.Random) -> str:
    """Turn a vendor name into something a bank statement would plausibly print."""
    words = name.split()
    short = " ".join(w[:rnd.randint(3, 5)].upper() for w in words[: rnd.randint(1, 2)])
    prefix = rnd.choice(["SQ *", "POS ", "UPI/", "CARD ", "TST* ", "PAYPAL *", ""])
    suffix = rnd.choice(["", " BLR", " IN", " 4471", " 0092", " ONLINE"])
    text = f"{prefix}{short}{suffix}".strip()
    if rnd.random() < 0.25:  # sometimes the bank truncates hard
        text = text[: rnd.randint(10, 16)]
    return text


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def build_receipt(vendor: Vendor, rnd: random.Random, date_str: str, n_items: int) -> tuple[Image.Image, dict]:
    size = rnd.choice([15, 16, 17])
    f = _font(vendor.font, size)
    fb = _font(MONO_B if vendor.font == MONO else SANS_B, size + 1)
    width = vendor.width + rnd.randint(-20, 20)
    pad = 30
    line_h = int(size * 1.5)
    rows: list[tuple[str, str]] = [("b", vendor.name)]
    rows += [("n", line) for line in vendor.lines]
    rows.append(("n", ""))
    rows.append(("n", f"DATE {date_str}    TIME {rnd.randint(9,20):02d}:{rnd.randint(0,59):02d}"))
    rows.append(("n", f"TERMINAL {rnd.randint(1,9):02d}  CASHIER {rnd.randint(1,12):02d}"))
    rows.append(("n", "-" * 34))

    chosen = rnd.sample(vendor.items, k=min(n_items, len(vendor.items)))
    items = []
    for name, price in chosen:
        qty = rnd.choices([1, 1, 1, 2, 2, 3], k=1)[0]
        line_total = round(price * qty, 2)
        items.append({"description": name, "qty": qty, "unit_price": round(price, 2), "line_total": line_total})
        rows.append(("n", name))
        rows.append(("n", f"  {qty} x {price:>9.2f}{line_total:>11.2f}"))

    subtotal = round(sum(i["line_total"] for i in items), 2)
    tax = round(subtotal * vendor.tax_rate, 2)
    total = round(subtotal + tax, 2)
    sym = CURRENCY_SYMBOL[vendor.currency]
    rows.append(("n", "-" * 34))
    rows.append(("n", f"SUBTOTAL{sym:>3}{subtotal:>12.2f}"))
    rows.append(("n", f"TAX {int(vendor.tax_rate*100)}%{subtotal * vendor.tax_rate:>13.2f}"))
    rows.append(("b", f"TOTAL{sym:>6}{total:>12.2f}"))
    rows.append(("n", "-" * 34))
    rows.append(("n", f"PAID BY CARD  **** {rnd.randint(1000,9999)}"))
    rows.append(("n", f"APPROVAL {rnd.randint(100000,999999)}"))
    rows += [("n", line) for line in vendor.footer]

    height = pad * 2 + line_h * len(rows)
    img = Image.new("L", (width, height), 246)
    draw = ImageDraw.Draw(img)
    y = pad
    for style, text in rows:
        font = fb if style == "b" else f
        if style == "b" and len(text) < 30:
            w = draw.textlength(text, font=font)
            draw.text(((width - w) / 2, y), text, font=font, fill=20)
        else:
            draw.text((pad, y), text, font=font, fill=20)
        y += line_h

    truth = {
        "vendor": vendor.name,
        "date": date_str,
        "currency": vendor.currency,
        "total": total,
        "tax": tax,
        "items": items,
    }
    return img, truth


def apply_degradation(img: Image.Image, kind: str, rnd: random.Random) -> Image.Image:
    if kind == "clean":
        out = img
    elif kind == "skew":
        out = img.rotate(rnd.uniform(2.0, 5.0) * rnd.choice([-1, 1]), expand=True,
                         fillcolor=200, resample=Image.BICUBIC)
    elif kind == "blur":
        out = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0.7, 1.4)))
    elif kind == "fade":
        out = img.point(lambda p: min(255, int(p * 0.55 + 120)))
    elif kind == "low_contrast":
        out = img.point(lambda p: min(255, int(p * 0.45 + 130)))
    elif kind == "shadow":
        out = img.copy()
        grad = Image.new("L", out.size, 0)
        d = ImageDraw.Draw(grad)
        for x in range(out.size[0]):
            d.line([(x, 0), (x, out.size[1])], fill=int(90 * (x / out.size[0])))
        out = Image.composite(Image.new("L", out.size, 120), out, grad.filter(ImageFilter.GaussianBlur(60)))
    elif kind == "crease":
        out = img.copy()
        d = ImageDraw.Draw(out)
        for _ in range(rnd.randint(1, 3)):
            x = rnd.randint(60, out.size[0] - 60)
            d.line([(x, 0), (x + rnd.randint(-25, 25), out.size[1])], fill=215, width=rnd.randint(2, 5))
        out = out.filter(ImageFilter.GaussianBlur(0.4))
    elif kind == "crop":
        w, h = img.size
        cut = rnd.uniform(0.04, 0.09)
        box = (int(w * cut * rnd.random()), int(h * cut * rnd.random()),
               int(w * (1 - cut * rnd.random())), int(h * (1 - cut * rnd.random())))
        out = img.crop(box)
    elif kind == "low_res":
        w, h = img.size
        small = img.resize((int(w * 0.45), int(h * 0.45)), Image.BILINEAR)
        out = small.resize((w, h), Image.BICUBIC)
    elif kind == "severe_blur":
        out = img.filter(ImageFilter.GaussianBlur(rnd.uniform(1.8, 2.6)))
    elif kind == "heavy_fade":
        out = img.point(lambda p: min(255, int(p * 0.30 + 165)))
    elif kind == "fold":
        out = img.copy()
        d = ImageDraw.Draw(out)
        y = int(out.size[1] * rnd.uniform(0.35, 0.65))
        d.rectangle([0, y - 12, out.size[0], y + 12], fill=235)
        d.line([(0, y), (out.size[0], y + rnd.randint(-6, 6))], fill=200, width=3)
        out = out.filter(ImageFilter.GaussianBlur(0.5))
    elif kind == "occlusion":
        out = img.copy()
        d = ImageDraw.Draw(out)
        w, h = out.size
        x0, y0 = rnd.randint(int(w * 0.3), int(w * 0.55)), rnd.randint(int(h * 0.25), int(h * 0.6))
        d.rectangle([x0, y0, x0 + int(w * 0.22), y0 + int(h * 0.28)], fill=190)
        out = out.filter(ImageFilter.GaussianBlur(0.6))
    elif kind == "rotated":
        out = img.rotate(90, expand=True, fillcolor=210)
        out = out.filter(ImageFilter.GaussianBlur(0.3))
    elif kind == "tiny":
        w, h = img.size
        small = img.resize((int(w * 0.28), int(h * 0.28)), Image.BILINEAR)
        out = small.resize((w, h), Image.BICUBIC)
    elif kind == "no_total":
        w, h = img.size
        out = img.crop((0, 0, w, int(h * 0.72))).filter(ImageFilter.GaussianBlur(0.4))
    elif kind == "skew_blur":
        out = img.rotate(rnd.uniform(-4.0, 4.0), expand=True, fillcolor=210, resample=Image.BICUBIC)
        out = out.filter(ImageFilter.GaussianBlur(0.8)).point(lambda p: min(255, int(p * 0.7 + 90)))
    else:
        out = img
    # thermal noise on everything
    px = out.load()
    for _ in range(int(out.size[0] * out.size[1] * 0.004)):
        x, y = rnd.randrange(out.size[0]), rnd.randrange(out.size[1])
        px[x, y] = min(255, px[x, y] + rnd.randint(0, 50))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--count", type=int, default=36)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--tier", default="normal", choices=["normal", "hard"])
    args = ap.parse_args()

    rnd = random.Random(args.seed)
    out = Path(args.out)
    (out / "receipts").mkdir(parents=True, exist_ok=True)

    receipts, statement = [], []
    start = 1
    for i in range(args.count):
        vendor = VENDORS[i % len(VENDORS)]
        day = rnd.randint(1, 28)
        month = rnd.choice([10, 11, 12])
        year = 2026
        date_iso = f"{year}-{month:02d}-{day:02d}"
        printed = f"{day:02d}/{month:02d}/{year}" if rnd.random() < 0.7 else f"{day:02d}-{month:02d}-{year}"
        n_items = rnd.choice([1, 2, 3, 4, 5, 6]) if rnd.random() < 0.8 else rnd.randint(7, 9)
        img, truth = build_receipt(vendor, rnd, printed, n_items)
        truth["date"] = date_iso  # canonical truth, printed form kept separately
        truth["date_printed"] = printed
        pool = DEGRADATIONS_HARD if args.tier == "hard" else DEGRADATIONS
        kind = pool[i % len(pool)]
        truth["degradation"] = kind
        if kind == "no_total":
            truth["total_visible"] = False
        img = apply_degradation(img, kind, rnd)
        rid = f"syn-{start+i:03d}"
        img.save(out / "receipts" / f"{rid}.png")
        (out / "receipts" / f"{rid}.json").write_text(json.dumps(truth, indent=1))
        receipts.append({"id": rid, "truth": truth})

        # statement line: amount matches, date within 0-2 days, description paraphrases the vendor
        stmt_day = day + rnd.choice([0, 0, 0, 1, 2])
        stmt_month = month
        if stmt_day > 28:
            stmt_day -= 3
        # real statements abbreviate, truncate and prefix the merchant; a description that spells
        # the vendor out would make the vendor tie-break look better than it is
        desc = _mangle(vendor.name, rnd)
        statement.append({
            "date": f"{year}-{stmt_month:02d}-{stmt_day:02d}",
            "description": desc,
            "amount": truth["total"],
            "currency": truth["currency"],
            "receipt_id": rid,
        })

    # distractors: ordinary statement activity that has no receipt
    for _ in range(8):
        statement.append({
            "date": f"2026-{rnd.choice([10,11,12]):02d}-{rnd.randint(1,28):02d}",
            "description": rnd.choice(["SALARY CREDIT", "ATM WITHDRAWAL", "NETFLIX SUBSCRIPTION",
                                       "ELECTRICITY BILL BESCOM", "TRANSFER TO SAVINGS",
                                       "MOBILE RECHARGE", "RENT PAYMENT", "INTEREST CREDIT"]),
            "amount": round(rnd.uniform(200, 45000), 2),
            "currency": "INR",
            "receipt_id": None,
        })
    statement.sort(key=lambda r: r["date"])

    # anomalies the reconciler must catch
    dup = receipts[0]
    (out / "receipts" / f"syn-dup-{dup['id']}.png").write_bytes((out / "receipts" / f"{dup['id']}.png").read_bytes())
    (out / "receipts" / f"syn-dup-{dup['id']}.json").write_text(json.dumps(dup["truth"], indent=1))
    missing = {"id": f"syn-missing", "truth": {"vendor": "CAFE UNKNOWN", "date": "2026-12-05",
                                              "currency": "INR", "total": 780.0, "tax": 0.0, "items": []}}
    statement.append({"date": "2026-12-05", "description": "POS CAFE UNKNOWN", "amount": 780.0,
                      "currency": "INR", "receipt_id": None})

    with open(out / "statement.csv", "w") as fh:
        fh.write("date,description,amount,currency\n")
        for row in statement:
            fh.write(f'{row["date"]},"{row["description"]}",{row["amount"]:.2f},{row["currency"]}\n')
    (out / "manifest.json").write_text(json.dumps({
        "seed": args.seed,
        "receipts": receipts,
        "statement": statement,
        "duplicate_receipt": f"syn-dup-{dup['id']}",
        "receipt_missing_for_line": "2026-12-05 POS CAFE UNKNOWN",
    }, indent=1))
    print(f"wrote {len(receipts) + 1} receipts and {len(statement)} statement lines to {out}")


if __name__ == "__main__":
    main()
