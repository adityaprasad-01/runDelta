"""Shared comparison model for terminal, HTML and CI."""

import csv
import difflib
import io
import json
from dataclasses import dataclass
from pathlib import Path

INLINE_DIFF_LIMIT = 16_384


@dataclass
class Change:
    name: str
    state: str
    detail: str


def _lines(name, payload):
    text = payload["text"]
    if not payload["truncated"]:
        try:
            suffix = Path(name).suffix.lower()
            if suffix == ".json":
                return json.dumps(json.loads(text), indent=2, sort_keys=True).splitlines()
            if suffix == ".csv":
                rows = csv.reader(io.StringIO(text, newline=""), strict=True)
                return [json.dumps(row, ensure_ascii=False) for row in rows]
        except (ValueError, RecursionError, csv.Error):
            pass
    return text.splitlines()


def describe(name, old, new):
    def size(part):
        return f"{part['size']:,} B" if part else "absent"

    note = f"{size(old)} -> {size(new)}"
    parts = [p for p in (old, new) if p]
    if any(p["text"] is None for p in parts):
        return note + " (binary content)"
    if any(p["truncated"] for p in parts):
        note += " (first 32 KiB shown)"
    left = _lines(name, old) if old else []
    right = _lines(name, new) if new else []
    if left == right:
        return note + " (no difference in normalized preview)"
    if len(left) + len(right) > 5000:
        return note + " (too many lines for inline diff)"
    lines = difflib.unified_diff(left, right, "before", "after", n=2, lineterm="")
    diff = "\n".join(lines)
    if len(diff) > INLINE_DIFF_LIMIT:
        note += f" (inline diff truncated at {INLINE_DIFF_LIMIT:,} characters)"
    return note + "\n" + diff[:INLINE_DIFF_LIMIT]


def changes(before, after):
    result = []
    if before["status"] != after["status"]:
        result.append(Change("Exit code", "changed", f"{before['status']} -> {after['status']}"))
    for category in ("streams", "files"):
        left, right = before[category], after[category]
        for name in sorted(left.keys() | right.keys()):
            old, new = left.get(name), right.get(name)
            if old and new and old["digest"] == new["digest"]:
                continue
            state = "added" if not old else "removed" if not new else "changed"
            label = name if category == "streams" else "./" + name
            result.append(Change(label, state, describe(name, old, new)))
    return result


def measurements(before, after):
    for key, label, unit in [("elapsed", "Wall time", "s"), ("cpu", "CPU time", "s"),
                             ("peak", "Peak RSS", "MiB")]:
        scale = 1048576 if key == "peak" else 1
        values = [r[key] / scale if r[key] is not None else None for r in (before, after)]
        yield label, unit, *values
    for name in sorted(before["metrics"].keys() | after["metrics"].keys()):
        yield name, "", before["metrics"].get(name), after["metrics"].get(name)


def value(number, unit):
    if number is None:
        return "n/a"
    if not unit:
        return str(number)
    return f"{number:.3f} {unit}"


def delta(old, new, unit):
    if old is None or new is None:
        return "n/a"
    if unit and old:
        return f"{(new - old) / old:+.1%}"
    return f"{new - old:+.6g}" + (f" {unit}" if unit else "")
