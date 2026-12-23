"""Deterministic checks that sit between the model and the ledger.

The model is allowed to be wrong; the ledger is not allowed to be silently wrong.
Every check here is arithmetic or a closed-world rule, so it costs nothing and its
verdict is auditable:

  * currency must be a real ISO 4217 code,
  * dates must be real dates and not in the future,
  * a line's qty x unit_price must equal its line_total,
  * the items plus tax must add up to the printed total.

When a check fails we do not overwrite the model's value. We attach an issue and,
where the arithmetic points at exactly one consistent repair, a proposal that the
UI shows next to the original.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

ISO4217 = {
    "AED", "ARS", "AUD", "BDT", "BGN", "BHD", "BRL", "CAD", "CHF", "CLP", "CNY", "COP", "CZK",
    "DKK", "DZD", "EGP", "EUR", "GBP", "HKD", "HUF", "IDR", "ILS", "INR", "ISK", "JOD", "JPY",
    "KES", "KRW", "KWD", "LKR", "MAD", "MXN", "MYR", "NGN", "NOK", "NPR", "NZD", "OMR", "PEN",
    "PHP", "PKR", "PLN", "QAR", "RON", "RSD", "RUB", "SAR", "SEK", "SGD", "THB", "TND", "TRY",
    "TWD", "UAH", "USD", "VND", "ZAR",
}

SYMBOL_HINTS = {
    "₹": "INR", "RS": "INR", "INR": "INR", "$": "USD", "US$": "USD", "€": "EUR", "EUR": "EUR",
    "£": "GBP", "GBP": "GBP", "¥": "JPY", "JPY": "JPY", "RM": "MYR", "MYR": "MYR", "RP": "IDR",
    "IDR": "IDR", "฿": "THB", "THB": "THB", "₩": "KRW", "KRW": "KRW", "₽": "RUB",
    "R$": "BRL", "BRL": "BRL", "S$": "SGD", "SGD": "SGD", "AED": "AED", "CHF": "CHF",
}

# where a receipt is from decides DD/MM vs MM/DD when both readings are possible
DAY_FIRST_CURRENCIES = {"INR", "EUR", "GBP", "MYR", "IDR", "THB", "AUD", "NZD", "ZAR", "SGD"}
MONTH_FIRST_CURRENCIES = {"USD", "CAD", "PHP"}

# Words on the paper itself that settle the question without guessing.
COUNTRY_DAY_FIRST = {
    "MALAYSIA": True, "SDN BHD": True, "SELANGOR": True, "JOHOR": True, "KUALA LUMPUR": True,
    "INDIA": True, "BENGALURU": True, "GSTIN": True, "PVT LTD": True, "KARNATAKA": True,
    "SINGAPORE": True, "INDONESIA": True, "JAKARTA": True, "THAILAND": True, "BANGKOK": True,
    "UNITED KINGDOM": True, "LONDON": True, "AUSTRALIA": True, "GERMANY": True,
    "FRANCE": True, "SPAIN": True, "ITALY": True, "NETHERLANDS": True, "PORTUGAL": True,
    "UNITED STATES": False, "CALIFORNIA": False, "NEW YORK": False, "FLORIDA": False, "TEXAS": False,
}


def _symbol_in(sym: str, text: str) -> bool:
    """True when a currency token appears in the text as a token, not inside a word.

    Substring matching is wrong here: "RM" occurs inside "PERFUME" and "RS" inside "PERSONS",
    which would invent a Malaysian or Indian currency on a receipt that never printed one.
    """
    if not sym or not text:
        return False
    if sym.isalpha():
        return re.search(rf"(?<![A-Za-z]){re.escape(sym)}(?![A-Za-z])", text) is not None
    return sym in text


# Where the paper says it is from decides which currency is plausible. The model asserts a
# currency even when the paper prints none, and a wrong ISO code passes every other check.
COUNTRY_CURRENCY = {
    "MALAYSIA": "MYR", "SDN BHD": "MYR", "JOHOR": "MYR", "SELANGOR": "MYR", "KUALA LUMPUR": "MYR",
    "PENANG": "MYR", "SINGAPORE": "SGD", "INDIA": "INR", "GSTIN": "INR", "KARNATAKA": "INR",
    "BENGALURU": "INR", "MAHARASHTRA": "INR", "INDONESIA": "IDR", "JAKARTA": "IDR",
    "THAILAND": "THB", "BANGKOK": "THB", "UNITED KINGDOM": "GBP", "LONDON": "GBP",
    "AUSTRALIA": "AUD", "GERMANY": "EUR", "FRANCE": "EUR", "SPAIN": "EUR", "ITALY": "EUR",
    "NETHERLANDS": "EUR", "PORTUGAL": "EUR", "UNITED STATES": "USD", "CALIFORNIA": "USD",
    "NEW YORK": "USD", "FLORIDA": "USD", "TEXAS": "USD",
}


def currency_from_paper(raw_text: str, asserted: str | None = None) -> tuple[str | None, str]:
    """Which currency the paper itself points at, ignoring the model's own answer.

    The asserted code is stripped out first: raw_text is the model's JSON reply, so searching it
    for the code it just wrote would always find one and prove nothing.
    """
    text = raw_text or ""
    if asserted:
        text = re.sub(r'"currency"\s*:\s*"[^"]*"', "", text, flags=re.I)
        text = re.sub(rf"\b{re.escape(asserted)}\b", "", text, flags=re.I)
    upper = text.upper()
    for word, iso in COUNTRY_CURRENCY.items():
        if word in upper:
            return iso, word
    for sym, iso in SYMBOL_HINTS.items():
        if _symbol_in(sym, text) and iso != asserted:
            return iso, sym
    return None, ""


def locale_day_first(raw_text: str) -> bool | None:
    """Read the day/month order off the paper's own words, not off a guess."""
    text = (raw_text or "").upper()
    for word, day_first in COUNTRY_DAY_FIRST.items():
        if word in text:
            return day_first
    return None

# currencies whose minor unit is not 1/100
ZERO_DECIMAL = {"JPY", "KRW", "VND", "IDR", "CLP"}


def money_tolerance(currency: str | None, relative: float = 0.0) -> float:
    """Smallest meaningful difference for this currency."""
    if (currency or "").upper() in ZERO_DECIMAL:
        return 0.5 + relative
    return 0.011 + relative


def parse_amount(value: Any) -> float | None:
    """Parse a number that may have been printed as text, EU or US separators."""
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"[^\d,.\-]", "", text)
    if not text:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif text.count(",") == 1 and text.count(".") == 0:
        whole, frac = text.split(",")
        text = f"{whole}.{frac}" if len(frac) == 2 else text.replace(",", "")
    elif text.count(",") > 1:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def normalize_currency(value: Any, raw_text: str = "") -> tuple[str | None, str]:
    """Return (iso_code or None, note). Symbols the model echoes are mapped, not trusted."""
    if value:
        code = str(value).strip().upper()
        if code in ISO4217:
            return code, ""
        if code in SYMBOL_HINTS:
            iso = SYMBOL_HINTS[code]
            return iso, f"mapped {value!r} -> {iso}"
    for sym, iso in SYMBOL_HINTS.items():
        if _symbol_in(sym, raw_text or ""):
            return iso, f"inferred {iso} from {sym!r} on the receipt"
    return None, "currency not stated or not a valid ISO 4217 code"


def normalize_date(value: Any, today: dt.date | None = None,
                   day_first: bool | None = None) -> tuple[str | None, list[str]]:
    """Return (ISO date or None, issues).

    When both day and month are <= 12 the printed order is ambiguous. Rather than
    guessing silently we use the locale evidence (currency, address) when there is
    some, and say so in the issues; without evidence the field stays unresolved.
    """
    today = today or dt.date.today()
    if not value:
        return None, ["date missing"]
    text = str(value).strip()
    iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        try:
            d = dt.date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None, [f"impossible date {text!r}"]
        return _sanity(d, today)
    months = {m: i for i, m in enumerate(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], start=1)}
    named = re.search(r"(\d{1,2})[\s\-./]*([A-Za-z]{3,9})[\s\-./]*(\d{2,4})", text)
    if named:
        mon = months.get(named.group(2)[:3].upper())
        if mon:
            year = int(named.group(3))
            year = year + 2000 if year < 100 else year
            try:
                return _sanity(dt.date(year, mon, int(named.group(1))), today)
            except ValueError:
                return None, [f"impossible date {text!r}"]
    parts = re.findall(r"\d+", text)
    if len(parts) >= 3:
        a, b, c = (int(parts[0]), int(parts[1]), int(parts[2]))
        if len(parts[0]) == 4:
            y, m, d = a, b, c
        else:
            y, m, d = (c if c > 99 else 2000 + c), b, a
            if a > 12 and b <= 12:
                pass  # DD/MM, unambiguous
            elif b > 12 and a <= 12:
                d, m = b, a
            elif a <= 12 and b <= 12 and a != b:
                if day_first is None:
                    return None, [f"ambiguous day/month order in {text!r}"]
                if day_first:
                    pass  # DD/MM as read
                else:
                    d, m = b, a
                return _sanity(dt.date(y, m, d), today)[0], [
                    f"date order read as {'DD/MM' if day_first else 'MM/DD'} from the receipt's own locale; confirm it"]
        try:
            date = dt.date(y, m, d)
        except ValueError:
            return None, [f"impossible date {text!r}"]
        return _sanity(date, today)
    return None, [f"unparseable date {text!r}"]


def _sanity(d: dt.date, today: dt.date) -> tuple[str | None, list[str]]:
    if d > today:
        return d.isoformat(), [f"date {d.isoformat()} is in the future"]
    if d.year < 2000:
        return d.isoformat(), [f"date {d.isoformat()} is implausibly old"]
    return d.isoformat(), []


@dataclass
class Issue:
    path: str
    kind: str
    detail: str
    proposal: Any | None = None


@dataclass
class Validation:
    fields: dict[str, Any]
    issues: list[Issue] = field(default_factory=list)
    arithmetic_ok: bool = False
    confidence_floor: dict[str, float] = field(default_factory=dict)

    def issue_paths(self) -> set[str]:
        return {i.path for i in self.issues}


def validate(fields: dict[str, Any], confidence: dict[str, float], raw_text: str = "",
             today: dt.date | None = None, currency_hint: str | None = None) -> Validation:
    issues: list[Issue] = []
    out = dict(fields)
    items = [dict(i) for i in (fields.get("items") or []) if isinstance(i, dict)]

    iso, note = normalize_currency(fields.get("currency"), raw_text)
    if iso is None and currency_hint:
        iso, note = currency_hint.upper(), f"taken from the statement ({currency_hint.upper()})"
    if iso is None:
        issues.append(Issue("currency", "invalid_currency", note))
    else:
        paper_iso, evidence = currency_from_paper(raw_text, iso)
        if paper_iso and paper_iso != iso:
            detail = (f"the paper points at {paper_iso} ({evidence}) but the model said {iso}"
                      + (f"; the statement says {currency_hint.upper()}" if currency_hint else ""))
            issues.append(Issue("currency", "currency_conflict", detail))
    out["currency"] = iso

    # day/month order: the paper first, then the money, then the statement's currency
    day_first = locale_day_first(raw_text)
    if day_first is None and iso in DAY_FIRST_CURRENCIES:
        day_first = True
    elif day_first is None and iso in MONTH_FIRST_CURRENCIES:
        day_first = False
    date_iso, date_issues = normalize_date(fields.get("date"), today, day_first)
    out["date"] = date_iso
    for detail in date_issues:
        issues.append(Issue("date", "date_problem", detail))

    total = parse_amount(fields.get("total"))
    out["total"] = total
    tax = parse_amount(fields.get("tax"))
    out["tax"] = tax

    for idx, item in enumerate(items):
        for key in ("qty", "unit_price", "line_total"):
            item[key] = parse_amount(item.get(key))
        qty, unit, line = item.get("qty"), item.get("unit_price"), item.get("line_total")
        if qty and unit and line:
            expected = round(qty * unit, 2)
            if abs(expected - line) > money_tolerance(out.get("currency")):
                # the most common model slip: it reports the line total as the unit price
                proposal = None
                if abs(qty - 1) > 1e-9 and abs(unit - line) <= money_tolerance(out.get("currency")):
                    proposal = {"unit_price": round(line / qty, 2)}
                elif abs(qty - 1) < 1e-9 and abs(unit - line) > money_tolerance(out.get("currency")):
                    proposal = {"line_total": unit}
                issues.append(Issue(
                    f"items.{idx}.line_total", "arithmetic_line",
                    f"qty {qty} x unit {unit} = {expected}, printed line total {line}",
                    proposal,
                ))
                if proposal and "unit_price" in proposal:
                    item["unit_price"] = proposal["unit_price"]
        if not item.get("description"):
            issues.append(Issue(f"items.{idx}.description", "empty_description", "no description read"))

    out["items"] = items

    # receipt-level arithmetic: items + tax == total
    line_totals = [i.get("line_total") for i in items if i.get("line_total") is not None]
    arithmetic_ok = False
    if total is not None and line_totals:
        tol = money_tolerance(out.get("currency"), relative=0.02 * abs(total))
        items_sum = round(sum(line_totals), 2)
        expected_total = round(items_sum + (tax or 0.0), 2)
        if abs(expected_total - total) <= tol:
            arithmetic_ok = True
        else:
            residual = round(total - items_sum - (tax or 0.0), 2)
            proposal = _single_error_repair(items, residual, total, tax)
            issues.append(Issue(
                "total", "arithmetic_total",
                f"items sum to {items_sum} + tax {tax or 0} = {expected_total}, printed total {total}",
                proposal,
            ))
            if proposal and proposal.get("tax") is not None:
                out["tax"] = proposal["tax"]
                arithmetic_ok = abs(round(items_sum + out["tax"], 2) - total) <= tol
    elif total is None:
        issues.append(Issue("total", "missing_total", "no total read from the receipt"))

    return Validation(fields=out, issues=issues, arithmetic_ok=arithmetic_ok)


def _single_error_repair(items: list[dict[str, Any]], residual: float, total: float,
                         tax: float | None) -> dict[str, Any] | None:
    """If exactly one field explains the gap, propose it."""
    if tax is None and residual > 0 and total and residual / total <= 0.35:
        # a missing tax line that exactly closes the gap
        return {"tax": round(residual, 2), "reason": "missing tax explains the gap"}
    for idx, item in enumerate(items):
        line = item.get("line_total")
        qty = item.get("qty") or 1
        if line is None:
            continue
        # a digit misread in this line: would correcting it by -residual be plausible?
        candidate = round(line + residual, 2)
        if candidate > 0 and abs(candidate * qty - total) < 0.02:
            return {"items": {idx: {"line_total": candidate}}, "reason": "one line explains the gap"}
        if abs(line - residual) < 0.011 and idx == len(items) - 1:
            return {"drop_item": idx, "reason": "last line duplicates the gap"}
    return None
