"""Opens a CSV, text or Excel file as columns of text, and notices signs that it was cut off."""
import csv
import io
import re
from collections import Counter
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path

TYPES = (".csv", ".txt", ".tsv", ".xlsx", ".xlsm")


class Stop(Exception):
    """Something a person has to sort out before the files can be compared."""


class Table:
    def __init__(self, name):
        self.name, self.columns, self.titles, self.rows = name, {}, {}, 0    # columns: {plain heading: [text]}
        self.cut = None          # why it looks cut off, in words
        self.ends_clean = None   # does the last line end with a line break? None for Excel
        self.uneven = 0          # lines with more or fewer cells than there are headings

    def rename(self, was, now):
        self.columns = {now if k == was else k: v for k, v in self.columns.items()}
        self.titles = {now if k == was else k: v for k, v in self.titles.items()}


def plain(heading):
    return " ".join(str(heading).split()).casefold()


def decode(path):
    """(text, whether it stops in the middle of a character)"""
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw[:len(raw) // 2 * 2].decode("utf-16", errors="replace"), len(raw) % 2 == 1
    if raw[:4] == b"PK\x03\x04":
        raise Stop(f"{path.name} is an Excel file with the wrong ending. Rename it to .xlsx.")
    if b"\0" in raw[:2000]:
        raise Stop(f"{path.name} can't be read as text. Save it again as CSV UTF-8.")
    try:
        return raw.decode("utf-8-sig"), False
    except UnicodeDecodeError as e:
        if e.start >= len(raw) - 3:
            return raw[:e.start].decode("utf-8-sig"), True
        return raw.decode("cp1252", errors="replace"), False


def split(text, sep):
    """(rows, whether the text stops inside a quoted value)"""
    try:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)), False
    except csv.Error as e:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=sep)), "end of data" in str(e)


def separator(text):
    lines = [x for x in text[:200_000].splitlines()[:50] if x.strip()]

    def score(sep):
        wide = Counter(len(r) for r in csv.reader(lines, delimiter=sep))
        return max((n * (width - 1) for width, n in wide.items()), default=0)
    return max(",;\t|", key=score)


def cell_text(cell):
    """What an Excel cell holds, as text. 00412 shown through a number format keeps its zeros."""
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v).upper()
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == time(0) else v.isoformat(" ", "seconds")
    if isinstance(v, float):
        return f"{Decimal(f'{v:.15g}'):f}"
    shape = cell.number_format or ""
    if isinstance(v, int) and len(shape) > 1 and set(shape) == {"0"}:
        return str(v).zfill(len(shape))
    return str(v)


def excel(path, sheet):
    try:
        import openpyxl
    except ImportError:
        raise Stop("Reading Excel files needs one install: pip install openpyxl")
    try:
        book = openpyxl.load_workbook(path, data_only=True, read_only=True)
        found = {}
        for s in book.worksheets:
            if sheet is None or plain(s.title) == plain(sheet):
                rows = [[cell_text(c) for c in row] for row in s.iter_rows()]
                if any(any(r) for r in rows):
                    found[s.title] = rows
        book.close()
    except Exception:
        raise Stop(f"{path.name} won't open as an Excel file. It may be cut off, damaged or have a password.")
    if len(found) > 1:
        raise Stop(f"{path.name} has more than one sheet with data. Which one should be compared? Add one of: "
                   + ", ".join(f'--sheet "{s}"' for s in found))
    if not found:
        raise Stop(f"{path.name} has no data" + (f" on a sheet called {sheet}." if sheet else "."))
    return next(iter(found.values()))


def read(path, ignore=(), sheet=None):
    path = Path(path)
    if not path.is_file():
        raise Stop(f"There's no file called {path.name} there.")
    if path.suffix.lower() not in TYPES:
        raise Stop(f"{path.name} isn't a CSV, text or Excel file. Save it as .csv or .xlsx.")
    t = Table(path.name)
    if path.suffix.lower().startswith(".xls"):
        rows = excel(path, sheet)
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        while rows and width and not any(r[width - 1] for r in rows):
            width, rows = width - 1, [r[:width - 1] for r in rows]
    else:
        text, half = decode(path)
        if not text.strip():
            raise Stop(f"{path.name} is empty.")
        rows, open_quote = split(text, separator(text))
        t.ends_clean = text[-1] == "\n" or text[-1] == "\r" and "\n" not in text
        if half or open_quote:
            t.cut = "it stops in the middle of a value"
    rows = [r for r in rows if any(c.strip() for c in r)]
    filled = Counter(sum(1 for c in r if c.strip()) for r in rows[:200])
    usual = max(filled, key=lambda n: (filled[n], n))
    top = next(i for i, r in enumerate(rows) if sum(1 for c in r if c.strip()) >= 0.7 * usual)      # skips titles above the headings
    heads, body = rows[top], rows[top + 1:]
    while heads and not heads[-1].strip() and all(len(r) < len(heads) or not r[len(heads) - 1].strip() for r in body):
        heads = heads[:-1]
    if sum(bool(re.fullmatch(r"[-$\d.,/ ]*\d[-\d.,/ ]*", h.strip())) for h in heads) * 2 >= len(heads):
        raise Stop(f"The first full line of {path.name} doesn't look like column headings. Add a heading line and try again.")
    if not body:
        raise Stop(f"{path.name} has headings but no rows.")
    width = len(heads)
    short = [len(r) != width and (len(r) < width or any(c.strip() for c in r[width:])) for r in body]
    if short[-1] and len(body[-1]) < width and sum(short[:-1]) <= 0.01 * len(body):
        t.cut = t.cut or "its last line is only partly there"
        short[-1] = False
    t.uneven, t.rows = sum(short), len(body)
    columns = zip(*(r if len(r) == width else (r + [""] * width)[:width] for r in body))
    hidden, seen = {plain(x) for x in ignore}, Counter()
    for n, (h, values) in enumerate(zip(heads, columns), 1):
        title = " ".join(h.split()) or f"Column {n}"
        if plain(title) in hidden:
            continue
        seen[plain(title)] += 1
        if seen[plain(title)] > 1:
            title += f" ({seen[plain(title)]})"
        t.columns[plain(title)], t.titles[plain(title)] = list(values), title
    if not t.columns:
        raise Stop(f"Every column in {path.name} is on the ignore list, so there's nothing to compare.")
    return t
