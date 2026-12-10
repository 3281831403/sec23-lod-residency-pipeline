"""Intake for raw lod mesh lines.

A line is kept only when every segment matches the documented contract, the
same contract the independent reference reader uses:

* exactly six ``|`` separated segments after stripping the line ends;
* a mesh name matching ``[a-z][a-z0-9_-]{1,15}``;
* an animation kind in :data:`KINDS` (surrounding spaces and case folded);
* four signed, at most seven digit integers for ``w``, ``h``, ``tris``,
  ``ms``, with ``w`` and ``h`` even and every value inside its range.

Anything else is dropped with a short reason code; a rejected line never
becomes a record and never reaches a later stage.  Each raw line costs one
meter unit whether it is kept or dropped, so intake cost is exactly the
number of lines fed in.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ('static', 'skinned', 'foliage', 'terrain')
_KIND_SET = frozenset(KINDS)

# (field, low, high, must_be_even) -- mirrors tests.test_public.FIELDS.
FIELDS = (
    ('w', 64, 7680, True),
    ('h', 64, 4320, True),
    ('tris', 100, 2000000, False),
    ('ms', 1, 2000, False),
)

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
NUMBER_PATTERN = re.compile(r"-?[0-9]{1,7}\Z")


def clean_kind(kind):
    """Normalise an anim spelling for storage."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, t1, t2, t3, t4 = parts
    if not NAME_PATTERN.match(name):
        return None, "bad_name"
    kind = clean_kind(kind)
    if kind not in _KIND_SET:
        return None, "bad_kind"
    values = {}
    for text, (field, low, high, even) in zip((t1, t2, t3, t4), FIELDS):
        if not NUMBER_PATTERN.match(text):
            return None, "bad_number"
        value = int(text)
        if even and value % 2:
            return None, "bad_even"
        if not low <= value <= high:
            return None, "bad_range"
        values[field] = value
    return (
        {
            "mesh": name,
            "anim": kind,
            "w": values["w"],
            "h": values["h"],
            "tris": values["tris"],
            "ms": values["ms"],
        },
        "",
    )


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.  Every raw line costs one unit.  Non-string inputs are
    rejected as malformed instead of raising.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        if not isinstance(line, str):
            _bump(reasons, "bad_fields")
            continue
        payload, code = check_line(line)
        if payload is None:
            _bump(reasons, code)
            continue
        payload["id"] = len(records)
        records.append(payload)
    return records, reasons
