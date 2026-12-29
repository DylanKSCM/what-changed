"""Turns hundreds of changes into a few sentences. 300 prices all up 4% is one sentence, not 300 rows."""
from collections import Counter, namedtuple
from decimal import Decimal

from .compare import show_id

MANY = 5            # numbers: this many moving by the same amount make one sentence
Group = namedtuple("Group", "kind text rows column")       # rows: changes, or row numbers for added and removed


def many(n, one, more=None):
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def num(x):
    x = float(x)
    return f"{x:,.0f}" if x == int(x) else f"{x:,.2f}"


def move(p):
    return f"{'up' if p > 0 else 'down'} {abs(p) * 100:.1f}".removesuffix(".0") + "%"


def all_are(r, rows, side):
    """What a set of rows has in common, such as every one being Region = North. (title, value, whether that's all of them)"""
    if len(rows) < 3:
        return None
    table, best = (r.old, r.new)[side], None
    for c, both in r.studied.items():
        col, values = both[side], table.columns[c]
        if col.kind in ("number", "date") and c not in r.key or not 1 < len(col.counts) <= max(50, table.rows // 50) or len(col.counts) * 3 > table.rows:
            continue
        v = values[rows[0]]
        if v.strip() and all(values[n] == v for n in rows):
            whole = col.counts[v] == len(rows)
            if not whole and col.counts[v] * 2 > table.rows:           # most rows are like that anyway
                continue
            if not best or whole > best[2]:
                best = (table.titles[c], v.strip(), whole)
    return best


def figures(rows):
    return [(c, float(c.a), float(c.b)) for c in rows if isinstance(c.a, Decimal) and isinstance(c.b, Decimal)]


def fits(rows, p):
    """The changes that are this percentage, allowing for rounding to the cent (or whatever the column rounds to)."""
    half = 0.5 * 10.0 ** -max((-c.b.as_tuple().exponent for c, _, _ in rows), default=0) + 1e-9
    return [c for c, a, b in rows if a and abs(b - a * (1 + p)) <= half and abs(b - a) > 4 * half]


def same_move(rows, least=0.2):
    """The most common single move among a column's number changes: (words, changes, the percentage or None)"""
    f = figures(rows)
    if len(f) < MANY:
        return None
    ratios = [b / a - 1 for _, a, b in f if a]
    tries = {p / k for k in (100, 1000) for p, _ in Counter(round(x * k) for x in ratios).most_common(3) if p}
    best = max(((fits(f, p), p) for p in sorted(tries, key=lambda p: (round(p * 1000) % 10 != 0, p))), key=lambda x: len(x[0]), default=([], 0))
    step, n = Counter(c.b - c.a for c, _, _ in f).most_common(1)[0]
    if n >= max(MANY, 0.5 * len(rows)) and n > len(best[0]):
        return f"{'up' if step > 0 else 'down'} by {num(abs(step))}", [c for c, _, _ in f if c.b - c.a == step], None
    if len(best[0]) >= max(MANY, least * len(rows)):
        return move(best[1]), best[0], best[1]
    return None


def said(v):
    return v if len(v) <= 40 else v[:39] + "\u2026"


def column_groups(r, col, rows):
    title, out, left = r.title(col), [], rows
    whole = r.matched

    def among(some):
        shared = all_are(r, [c.new_row for c in some], 1)
        return f", all of them {shared[0]} = {said(shared[1])}" if shared and len(some) < whole else ""
    for _ in range(3):
        found = same_move(left)
        if not found:
            break
        words, some, _ = found
        out.append(Group("changed", f"{title}: {'all ' if len(some) == whole else ''}{many(len(some), 'row')} went {words}{among(some)}.", some, col))
        ids = {id(c) for c in some}
        left = [c for c in left if id(c) not in ids]
    lost, came = [c for c in left if c.b == ""], [c for c in left if c.a == ""]
    for some, words in ((lost, "had a value and {} now blank"), (came, "{} blank before and now filled in")):
        if some:
            verb = ("is" if len(some) == 1 else "are") if some is lost else ("was" if len(some) == 1 else "were")
            out.append(Group("changed", f"{title}: {many(len(some), 'row')} {words.format(verb)}{among(some)}.", some, col))
    left = [c for c in left if c.a != "" and c.b != ""]
    number = figures(left)
    if len(number) < len(left):
        texts = Counter((c.a, c.b) for c in left if not isinstance(c.a, Decimal) or not isinstance(c.b, Decimal))
        for (a, b), n in texts.most_common(8):
            if n >= 3:
                some = [c for c in left if (c.a, c.b) == (a, b)]
                out.append(Group("changed", f"{title}: {many(n, 'row')} went from {said(some[0].was.strip())} to {said(some[0].now.strip())}{among(some)}.", some, col))
                left = [c for c in left if (c.a, c.b) != (a, b)]
    if left:
        number, other = figures(left), " other" if out else ""
        up = sum(b > a for _, a, b in number)
        down = len(number) - up
        ways = "" if len(number) < len(left) or len(left) == 1 else ", all up" if not down else ", all down" if not up else f", {up:,} up and {down:,} down"
        left = sorted(left, key=lambda c: -abs(float(c.b) / float(c.a) - 1) if isinstance(c.a, Decimal) and isinstance(c.b, Decimal) and c.a else 0)
        first = left[0]
        example = f" ({show_id(first.id)}: {said(first.was.strip())} to {said(first.now.strip())})" if len(left) == 1 else ""
        out.append(Group("changed", f"{title}: {many(len(left), 'other change' if other else 'change')}{ways}{example}.", left, col))
    return out


def groups(r):
    out = []
    for kind, rows, side in (("removed", r.removed, 0), ("added", r.added, 1)):
        if rows:
            shared = all_are(r, rows, side)
            text = f"{many(len(rows), 'row')} {'was' if len(rows) == 1 else 'were'} {kind}"
            if shared:
                text += f", all of them {shared[0]} = {said(shared[1])}"
                if shared[2]:
                    text += ". Nothing is left for it today" if side == 0 else ". It wasn't in the last file" if not _seen(r, shared) else ""
            elif len(rows) <= 3:
                text += ": " + ", ".join(said(show_id((r.ids_old, r.ids_new)[side][n])) for n in rows)
            out.append(Group(kind, text + ".", rows, None))
    for col, (a, b) in r.rolled.items():
        out.append(Group("changed", f"{r.title(col)}: every row went from {a.strip()} to {b.strip()}.", [], col))
    for col, rows in r.changes.items():
        out += column_groups(r, col, rows)
    return out


def _seen(r, shared):
    return any(shared[1] in (v.strip() for v in r.studied[c][0].counts) for c in r.studied if r.title(c) == shared[0])
