"""Matches the rows of two files by ID and works out what was added, removed and changed."""
import re
from collections import Counter, defaultdict, namedtuple
from difflib import SequenceMatcher

from .read import Stop
from .values import study, tidy

Change = namedtuple("Change", "id old_row new_row was now a b")     # was/now as written in the files, a/b as understood
ID_WORDS = {"id", "ids", "sku", "code", "no", "no.", "number", "num", "item", "ref", "reference", "key", "order", "line", "account", "upc", "ean", "part", "#"}


class Ask(Stop):
    """The files can't settle it, so a person has to."""


class Result:
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.key, self.key_note, self.ids_old, self.ids_new = [], "", [], []
        self.added, self.removed, self.matched = [], [], 0
        self.changes, self.rolled, self.studied = {}, {}, {}
        self.repeated = []              # [(id, rows before, rows today)] where nobody can say which row became which
        self.repeats_today = self.no_id = 0
        self.new_columns, self.lost_columns, self.renames, self.new_ids, self.notes = [], [], [], [], []

    def title(self, col):
        return self.new.titles.get(col) or self.old.titles.get(col) or col

    @property
    def changed_rows(self):
        return len({c.new_row for rows in self.changes.values() for c in rows})

    @property
    def same(self):
        return not (self.added or self.removed or self.changes or self.repeated or self.new_columns or self.lost_columns)


def id_text(v):
    v = tidy(v)
    if v[:1] != "0" and re.fullmatch(r"\d{1,3}(,\d{3})+(\.0+)?|\d+\.0+", v):
        return v.replace(",", "").split(".")[0]
    return v


def ids(table, key):
    parts = []
    for k in key:
        read = {v: id_text(v) for v in set(table.columns[k])}
        parts.append([read[v] for v in table.columns[k]])
    return parts[0] if len(parts) == 1 else list(zip(*parts))


def show_id(i):
    return i if isinstance(i, str) else " / ".join(i)


def renamed_column(col, old, new, options):
    """The new column holding nearly the same set of values as a column that's gone."""
    before = {id_text(v) for v in old.columns[col]} - {""}
    score = {c: len(before & {id_text(v) for v in new.columns[c]}) / max(len(before), 1) for c in options}
    best = max(score, key=score.get, default=None)
    return best if best and score[best] >= 0.8 and len(before) >= 3 else None


def find_key(old, new, given, remembered):
    """The column or columns that name a row. Stops with a question when the files don't make it clear."""
    if given or remembered:
        key = given or remembered
        for k in key:
            for t in (old, new):
                if k in t.columns:
                    continue
                title = old.titles.get(k) or new.titles.get(k) or k
                other = renamed_column(k, old, new, [c for c in new.columns if c not in old.columns]) if t is new and k in old.columns else None
                raise Ask(f"The ID column {title} isn't in {t.name}." + (
                    f" {new.titles[other]} holds nearly the same values. If it was renamed, run again with --renamed \"{title}={new.titles[other]}\"" if other
                    else f" Its columns are: {', '.join(t.titles.values())}. Choose with --key \"COLUMN\""))
        return key, "you said so" if given else "used last time"

    common = [c for c in old.columns if c in new.columns]
    usable = []
    for c in common:
        a, b, *_ = study(old.columns[c][:5000], new.columns[c][:5000])
        parts = any(v % 1 for v, _ in list(a.numbers.values())[:500])
        if a.kind not in ("date", "blank") and not parts and a.blank + b.blank == 0:
            usable.append(c)

    def unique(cols):
        """Never repeated in one file, hardly ever in the other, and mostly the same IDs in both."""
        x, y = ids(old, cols), ids(new, cols)
        sx, sy = set(x), set(y)
        parts = sorted((len(sx) / len(x), len(sy) / len(y)))
        return parts[1] == 1 and parts[0] >= 0.95 and len(sx & sy) >= 0.5 * min(len(sx), len(sy))

    def like_id(cols):
        return all(set(re.split(r"[\s_/-]+", c)) & ID_WORDS for c in cols)

    found = [[c] for c in usable if unique([c])]
    if not found:
        found = [[a, b] for i, a in enumerate(usable) for b in usable[i + 1:] if unique([a, b])]
    named = [k for k in found if like_id(k)]
    pick = found if len(found) == 1 else named if len(named) == 1 else None
    if pick:
        return pick[0], "the only one that names each row once" if len(found) == 1 else "it names each row once and is headed like an ID"
    options = found[:4] or [[c] for c in common[:4]]
    why = "More than one column could be the ID" if found else "No column names each row once in both files"
    raise Ask(f"{why}. Which should be used to match rows? Add one of: "
              + ", ".join('--key "' + ",".join(old.titles[c] for c in k) + '"' for k in options))


def match(r, meaning, shared):
    """Pairs up the rows. Where an ID appears more than once, rows that are the same all through are paired first."""
    at_old, at_new = dict(zip(r.ids_old, range(r.old.rows))), dict(zip(r.ids_new, range(r.new.rows)))
    many_old = Counter(r.ids_old) if len(at_old) < r.old.rows else {}
    many_new = Counter(r.ids_new) if len(at_new) < r.new.rows else {}
    twice_old, twice_new = ({i for i, n in many.items() if n > 1} for many in (many_old, many_new))
    empty = {i for i in ("", ("",) * len(r.key)) if i in at_old or i in at_new}
    hard = twice_old | twice_new | empty
    r.repeats_today, r.no_id = len(twice_new - empty), sum(many_new.get(i, int(i in at_new)) for i in empty)
    pairs = [(at_old[i], n) for n, i in enumerate(r.ids_new) if i in at_old and i not in hard]
    r.added = [n for n, i in enumerate(r.ids_new) if i not in at_old and i not in hard]
    r.removed = [n for n, i in enumerate(r.ids_old) if i not in at_new and i not in hard]
    if hard:
        where = {i: ([], []) for i in hard}
        for side, every in enumerate((r.ids_old, r.ids_new)):
            for n, i in enumerate(every):
                if i in hard:
                    where[i][side].append(n)
        for i, sides in where.items():
            whole = [defaultdict(list), defaultdict(list)]
            for side, table in enumerate((r.old, r.new)):
                for n in sides[side]:
                    whole[side][tuple(meaning[c][side][table.columns[c][n]] for c in shared)].append(n)
            for row in list(whole[0]):
                while whole[0][row] and whole[1].get(row):
                    pairs.append((whole[0][row].pop(0), whole[1][row].pop(0)))
            before, today = ([n for rows in w.values() for n in rows] for w in whole)
            if i in empty or not before or not today:
                r.removed += before
                r.added += today
            elif sum(map(bool, whole[0].values())) == sum(map(bool, whole[1].values())) == 1:       # copies of one row became copies of another
                both = min(len(before), len(today))
                pairs += zip(before[:both], today[:both])
                r.removed += before[both:]
                r.added += today[both:]
            else:
                r.repeated.append((i, before, today))
        r.added.sort()
        r.removed.sort()
    r.matched = len(pairs)
    return pairs


def loose(i):
    """An ID without its capitals, punctuation and leading zeros."""
    return re.sub(r"[\W_]+|(?<![^\W_])0+(?=\w)", "", show_id(i).casefold())


def suggest_ids(r, meaning, shared):
    """A row that's gone and a new one that's nearly identical: perhaps the same thing under a new ID."""
    if not (r.added and r.removed):
        return
    gone, come = defaultdict(list), defaultdict(list)
    for rows, ids_, box in ((r.removed, r.ids_old, gone), (r.added, r.ids_new, come)):
        for n in rows:
            box[loose(ids_[n])].append(n)
    used_old, used_new = set(), set()

    def suggest(a, b, why):
        used_old.add(a)
        used_new.add(b)
        r.new_ids.append((a, b, why))
    for k in gone:
        if k and len(gone[k]) == 1 and len(come.get(k, ())) == 1:
            suggest(gone[k][0], come[k][0], "The ID is the same apart from zeros in front, capitals or punctuation")
    for part in r.key:
        rest = [c for c in shared if c != part]
        others = [c for c in rest if c not in r.key]
        for left_out in [None] + (others if len(others) >= 3 else []):
            cols = [c for c in rest if c != left_out]
            if len(others) - (left_out is not None) < 2:
                continue
            seen = [defaultdict(list), defaultdict(list)]
            for side, (table, rows, used) in enumerate(((r.old, r.removed, used_old), (r.new, r.added, used_new))):
                for n in rows:
                    if n not in used:
                        row = tuple(meaning[c][side][table.columns[c][n]] for c in cols)
                        if sum(v != "" for v in row) >= 2:
                            seen[side][row].append(n)
            both = {row for row in seen[0] if len(seen[0][row]) == 1 and len(seen[1].get(row, ())) == 1}
            if both:                                    # a match only means something if no other row looks like that too
                like = Counter(row for row in zip(*([meaning[c][0][v] for v in r.old.columns[c]] for c in cols)) if row in both)
                for row in sorted(both, key=lambda x: seen[0][x][0]):
                    if like[row] == 1:
                        suggest(seen[0][row][0], seen[1][row][0], "Everything else is the same" if left_out is None else f"Everything else is the same except {r.title(left_out)}")


def suggest_columns(r, pairs):
    for lost in r.lost_columns:
        best = None
        for new in r.new_columns:
            a, b, ma, mb, _ = study(r.old.columns[lost], r.new.columns[new])
            same = sum(ma[r.old.columns[lost][i]] == mb[r.new.columns[new][j]] for i, j in pairs) / max(len(pairs), 1)
            if same >= 0.9 and len(a.distinct) > 1:
                best = max(best or (0, ""), (same, new, f"{same:.0%} of the values are the same" if same < 1 else "every value is the same"))
            elif a.kind == b.kind and SequenceMatcher(None, lost, new).ratio() >= 0.6:
                best = max(best or (0, ""), (same / 2, new, "the headings are alike and both hold " + {"text": "text", "number": "numbers", "date": "dates"}.get(a.kind, "blanks")))
        if best:
            r.renames.append((lost, best[1], best[2]))


def compare(old, new, key=(), remembered=(), renamed=None, day_first=None):
    r = Result(old, new)
    for was, now in (renamed or {}).items():
        if was in old.columns and now in new.columns and now not in old.columns:
            old.rename(was, now)
            r.notes.append(f"{old.titles[now]} is now headed {new.titles[now]}, as you said.")
    r.key, r.key_note = find_key(old, new, list(key), list(remembered))
    r.ids_old, r.ids_new = ids(old, r.key), ids(new, r.key)
    r.lost_columns = [c for c in old.columns if c not in new.columns]
    r.new_columns = [c for c in new.columns if c not in old.columns]
    meaning, shared = {}, [c for c in old.columns if c in new.columns]
    for c in shared:
        a, b, ma, mb, note = study(old.columns[c], new.columns[c], day_first)
        r.studied[c], meaning[c] = (a, b), (ma, mb)
        if note:
            r.notes.append(f"{new.titles[c]}: {note} Set day_first in the settings if that's wrong.")
        if c not in r.key and a.kind == b.kind == "date" and new.rows > 1 and len({*ma.values()}) == len({*mb.values()}) == 1 and {*ma.values()} != {*mb.values()}:
            r.rolled[c] = (a.distinct[0], b.distinct[0])
    if [c for c in old.columns if c in shared] != [c for c in new.columns if c in shared]:
        r.notes.append("The columns are in a different order. That isn't counted as a change.")
    steady = [c for c in shared if c not in r.rolled]
    pairs = match(r, meaning, steady)
    if r.no_id:
        r.notes.append(f"{r.no_id:,} {'row has' if r.no_id == 1 else 'rows have'} no ID, so {'it' if r.no_id == 1 else 'they'} could only be matched as whole rows.")
    for c in steady:
        if c in r.key:
            continue
        (ma, mb), x, y = meaning[c], old.columns[c], new.columns[c]
        rows = [Change(r.ids_new[j], i, j, x[i], y[j], ma[x[i]], mb[y[j]]) for i, j in pairs if x[i] != y[j] and ma[x[i]] != mb[y[j]]]
        if rows:
            r.changes[c] = rows
    suggest_ids(r, meaning, steady)
    suggest_columns(r, pairs)
    return r
