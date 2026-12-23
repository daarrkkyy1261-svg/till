"""Structured extraction from a receipt photo, with per-field confidence.

The prompt asks for a small fixed JSON shape. The confidence for each field is
derived from the model's own token probabilities over that field's value, which
is the only calibrated signal a 850M model gives us for free.

Nothing here post-processes the numbers into "looking right": normalisation and
arithmetic checks live in validate.py, so a field's confidence always describes
what the model actually said.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .model import ModelReply, ModelServer

SCHEMA_HINT = (
    '{"vendor": string, "date": "YYYY-MM-DD", "currency": string, '
    '"total": number, "tax": number|null, '
    '"items": [{"description": string, "qty": number|null, "unit_price": number|null, "line_total": number|null}]}'
)

RULES = (
    "Reply with one JSON object and nothing else. Copy text exactly as printed, in the receipt's own language. "
    "Use null for anything not visible. Never invent items, taxes or totals. "
    "qty is the quantity of that line, unit_price the price of one unit, line_total the amount charged for the line. "
    "total is the final amount paid. date is the purchase date in YYYY-MM-DD. currency is the ISO code of the money on the receipt."
)

PROMPT = f"Read this receipt and reply with JSON in exactly this shape:\n{SCHEMA_HINT}\n{RULES}"


@dataclass
class Extraction:
    fields: dict[str, Any]
    confidence: dict[str, float] = field(default_factory=dict)
    raw_text: str = ""
    json_ok: bool = False
    seconds: float = 0.0
    completion_tokens: int = 0
    error: str | None = None

    def flat(self) -> dict[str, Any]:
        """Flatten items into dotted paths, e.g. items.0.line_total."""
        out: dict[str, Any] = {}
        for key, value in self.fields.items():
            if isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        for k, v in item.items():
                            out[f"{key}.{i}.{k}"] = v
                    else:
                        out[f"{key}.{i}"] = item
            else:
                out[key] = value
        return out


# --------------------------------------------------------------------------
# JSON text handling
# --------------------------------------------------------------------------
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def strip_fences(text: str) -> str:
    m = _FENCE.search(text)
    return m.group(1) if m else text


def find_json_object(text: str) -> tuple[str, int] | None:
    """Return (substring, start index) of the first balanced {...} block."""
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1], start
        start = text.find("{", start + 1)
    return None


def scalar_spans(text: str) -> dict[str, tuple[int, int]]:
    """Map JSON path -> (start, end) character span of each scalar value."""
    spans: dict[str, tuple[int, int]] = {}
    n = len(text)

    def ws(i: int) -> int:
        while i < n and text[i] in " \t\r\n":
            i += 1
        return i

    def parse_value(i: int, path: str) -> int:
        i = ws(i)
        if i >= n:
            return i
        ch = text[i]
        if ch == "{":
            i = ws(i + 1)
            if i < n and text[i] == "}":
                return i + 1
            while i < n:
                i = ws(i)
                if i >= n or text[i] != '"':
                    return i
                key_start = i
                i = parse_string(i)
                key = json.loads(text[key_start:i])
                i = ws(i)
                if i < n and text[i] == ":":
                    i += 1
                i = parse_value(i, f"{path}.{key}" if path else key)
                i = ws(i)
                if i < n and text[i] == ",":
                    i += 1
                    continue
                if i < n and text[i] == "}":
                    return i + 1
                return i
            return i
        if ch == "[":
            i = ws(i + 1)
            if i < n and text[i] == "]":
                return i + 1
            idx = 0
            while i < n:
                i = parse_value(i, f"{path}.{idx}")
                idx += 1
                i = ws(i)
                if i < n and text[i] == ",":
                    i += 1
                    continue
                if i < n and text[i] == "]":
                    return i + 1
                return i
            return i
        if ch == '"':
            end = parse_string(i)
            spans[path] = (i, end)
            return end
        # number / true / false / null
        j = i
        while j < n and text[j] not in ",}] \t\r\n":
            j += 1
        spans[path] = (i, j)
        return j

    def parse_string(i: int) -> int:
        j = i + 1
        while j < n:
            if text[j] == "\\":
                j += 2
                continue
            if text[j] == '"':
                return j + 1
            j += 1
        return n

    parse_value(0, "")
    return spans


def _token_prob(logprob: float) -> float:
    return math.exp(min(0.0, max(-20.0, logprob)))


def field_confidence(reply: ModelReply, json_start: int) -> tuple[dict[str, float], dict[str, int]]:
    """Geometric-mean token probability over each field's value tokens."""
    spans = scalar_spans(reply.text[json_start:])
    offsets = reply.char_offsets()
    conf: dict[str, float] = {}
    counts: dict[str, int] = {}
    for path, (s, e) in spans.items():
        s += json_start
        e += json_start
        probs = [
            _token_prob(lp)
            for (ts, te), lp in zip(offsets, reply.logprobs)
            if te > s and ts < e
        ]
        if not probs:
            conf[path] = 0.0
            counts[path] = 0
            continue
        # geometric mean keeps long values from being punished for length alone
        conf[path] = math.exp(sum(math.log(p) for p in probs) / len(probs))
        counts[path] = len(probs)
    return conf, counts


def _coerce(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["vendor"] = payload.get("vendor")
    out["date"] = payload.get("date")
    out["currency"] = payload.get("currency")
    out["total"] = payload.get("total")
    out["tax"] = payload.get("tax")
    items = payload.get("items")
    out["items"] = items if isinstance(items, list) else []
    return out


def extract(
    server: ModelServer,
    image: str | Path,
    prompt: str = PROMPT,
    max_tokens: int = 640,
    temperature: float = 0.0,
) -> Extraction:
    reply = server.chat(prompt=prompt, images=[image], max_tokens=max_tokens, temperature=temperature)
    cleaned = strip_fences(reply.text)
    found = find_json_object(cleaned)
    if found is None:
        return Extraction(
            fields={}, raw_text=reply.text, json_ok=False, seconds=reply.seconds,
            completion_tokens=reply.completion_tokens, error="no JSON object in reply",
        )
    blob, start_in_cleaned = found
    # map back to the reply text so token offsets line up
    start = reply.text.find(blob)
    try:
        payload = json.loads(blob)
        if not isinstance(payload, dict):
            raise ValueError("top level is not an object")
    except (json.JSONDecodeError, ValueError) as exc:
        return Extraction(
            fields={}, raw_text=reply.text, json_ok=False, seconds=reply.seconds,
            completion_tokens=reply.completion_tokens, error=f"bad JSON: {exc}",
        )
    fields = _coerce(payload)
    conf, _counts = field_confidence(reply, start if start >= 0 else start_in_cleaned)
    # normalise span paths: ".vendor" -> "vendor", ".items.0.total" -> "items.0.total"
    conf = {k.lstrip("."): v for k, v in conf.items()}
    return Extraction(
        fields=fields, confidence=conf, raw_text=reply.text, json_ok=True,
        seconds=reply.seconds, completion_tokens=reply.completion_tokens,
    )
