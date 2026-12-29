"""Reads one column's values, so 1,200.00 and 1200, or 3/2/2026 and 2026-03-02, count as the same thing."""
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal

SIGNS = "$€£¥"
NUMBER = re.compile(rf"([-+]?)\s*([{SIGNS}]?)\s*([-+]?)(\d{{1,3}}(?:,\d{{3}})+|\d+)?(\.\d+)?\s*([%{SIGNS}]?)(-?)")
POWER = re.compile(r"-?\d(\.\d+)?E\+\d+")
COMMA = re.compile(rf"[-+(]?\s*[{SIGNS}]?\s*-?(\d{{1,3}}(\.\d{{3}})+,\d+|\d+,(\d{{1,2}}|\d{{4,}}))\s*[%{SIGNS}]?\)?-?")
CLOCK = r"(?:[T ]+(\d{1,2}):(\d\d)(?::(\d\d))?(?:\.\d+)?Z?\s*([AaPp][Mm])?)?"
ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + CLOCK)
SLASH = re.compile(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d\d)" + CLOCK)
WORDS = re.compile(r"(\d{1,2})[- ]([A-Za-z]{3,9})\.?,?[- ](\d{4}|\d\d)|([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})")
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def tidy(text):
    return " ".join(text.split())


def number(text, comma=False):
    """(value, currency sign), or None. 00417 is a code, not a number."""
    s = text.strip()
    if not s or not (s[-1].isdigit() or s[-1] in ")%-" + SIGNS):
        return None
    if comma:
        s = s.replace(".", "").replace(",", ".")
    minus = s[0] == "(" and s[-1] == ")"
    m = NUMBER.fullmatch(s[1:-1].strip() if minus else s)
    if not m:
        return (Decimal(s), "") if POWER.fullmatch(s) else None
    before, sign, inner, whole, part, after, behind = m.groups()
    if not (whole or part) or (whole and len(whole) > 1 and whole[0] == "0"):
        return None
    value = Decimal((whole or "0").replace(",", "") + (part or ""))
    if after == "%":
        value, after = value / 100, ""
    return (-value if minus or "-" in (before, inner, behind) else value), sign or after


def day(text, day_first=False):
    """The date as 2026-03-02, with the time if there is one, or None."""
    s = tidy(text)
    clock = ()
    if m := ISO.fullmatch(s):
        y, mo, d, *clock = m.groups()
    elif m := SLASH.fullmatch(s):
        a, _, b, y, *clock = m.groups()
        mo, d = (b, a) if day_first else (a, b)
    elif m := WORDS.fullmatch(s):
        d, mo, y = (m[1], m[2], m[3]) if m[1] else (m[5], m[4], m[6])
        mo = MONTHS.get(mo[:3].lower(), 0)
    else:
        return None
    y = int(y) + (2000 if len(y) == 2 else 0)
    h, mi, sec, half = clock or (None,) * 4
    hour = int(h or 0)
    if half:
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
    try:
        when = datetime(y, int(mo), int(d), hour, int(mi or 0), int(sec or 0))
    except ValueError:
        return None
    return when.date().isoformat() if not (hour or when.minute or when.second) else when.isoformat(" ")


class Column:
    """What kind of thing one file's column holds. Each different value is read once."""

    def __init__(self, values):
        self.counts = Counter(values)
        self.blank = sum(n for v, n in self.counts.items() if not v or v.isspace())
        self.filled = len(values) - self.blank
        distinct = [v for v in self.counts if v and not v.isspace()]
        with_comma = any("," in v and COMMA.fullmatch(v.strip()) for v in distinct)
        self.comma = with_comma and not any(re.search(r"\d\.\d{1,2}\D*$", v) for v in distinct)
        self.numbers = {v: n for v in distinct if (n := number(v, self.comma))}
        slashed = [m for v in distinct if v not in self.numbers and (m := SLASH.fullmatch(tidy(v)))]
        firsts, seconds = {int(m[1]) > 12 for m in slashed}, {int(m[3]) > 12 for m in slashed}
        self.day_first = True if True in firsts and True not in seconds else False if True in seconds else None
        self.unsure = slashed[0][0] if slashed and self.day_first is None else None      # could be day first or month first
        self.dates = {}
        self.as_number = sum(self.counts[v] for v in self.numbers)
        self.signs = {s for _, s in self.numbers.values() if s}
        self.distinct = distinct

    def read_dates(self, day_first):
        self.dates = {v: d for v in self.distinct if v not in self.numbers and (d := day(v, day_first))}
        self.as_date = sum(self.counts[v] for v in self.dates)
        self.kind = "blank" if not self.filled else "date" if self.as_date * 2 >= self.filled else "number" if self.as_number * 2 >= self.filled else "text"

    def total(self):
        return sum((n * self.numbers[v][0] for v, n in self.counts.items() if v in self.numbers), Decimal(0))


def study(old, new, day_first=None):
    """Both files' versions of one column, and a table of same-meaning values for each."""
    a, b = Column(old), Column(new)
    note = None
    known = next((x for x in (a.day_first, b.day_first, day_first) if x is not None), None)
    for c in (a, b):
        if c.unsure and known is not None:
            c.unsure = None
        c.read_dates(c.day_first if c.day_first is not None else bool(known))
    if (a.unsure or b.unsure) and "date" in (a.kind, b.kind):
        note = f"Dates like {a.unsure or b.unsure} could be day first or month first. They were read as month first."
    kinds = {a.kind, b.kind}
    signed = len(a.signs | b.signs) > 1

    def meaning(c):
        out = {}
        for v in c.counts:
            if "number" in kinds and v in c.numbers:
                out[v] = c.numbers[v] if signed else c.numbers[v][0]
            elif "date" in kinds and v in c.dates:
                out[v] = c.dates[v]
            else:
                out[v] = tidy(v)
        return out
    return a, b, meaning(a), meaning(b), note
