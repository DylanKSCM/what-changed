"""Decides whether today's file looks safe to use, against past files. The history holds counts and totals, never values."""
import json
import os
import time
from datetime import date, timedelta
from statistics import mean, median

from .groups import all_are, many, move, num, same_move
from .read import Stop, plain

USE, LOOK, STOP = 0, 1, 2
VERDICT = {USE: "Use it", LOOK: "Look first", STOP: "Don't use it"}
CHECKS = {
    "fewer_rows": "Far fewer rows than usual", "more_rows": "Far more rows than usual", "ids_gone": "Many IDs gone since the last file",
    "cut_off": "Cut off part way", "broken_lines": "Lines that don't fit the headings", "missing_column": "A column is missing",
    "went_blank": "A column went blank", "type_changed": "A column holds a different kind of value", "new_values": "Values the last file didn't have",
    "repeated_ids": "The same ID more than once", "many_changed": "Many rows changed at once", "totals_moved": "A total moved more than usual",
    "stale": "Same as last time", "old_date": "The newest date inside is old"}


def load_settings(path, base):
    """The settings that come with the tool, with one list's own settings on top."""
    def read(p):
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            raise Stop(f"There's no settings file called {p.name} there.")
        except (ValueError, OSError):
            raise Stop(f"{p.name} isn't valid JSON. Look for a missing comma or quote mark.")
    s = read(base)
    own = read(path) if path else {}
    if not isinstance(own, dict):
        raise Stop(f"{path.name} should be a set of names and values in curly brackets.")
    for k, v in own.items():
        if k not in s:
            raise Stop(f"{path.name} has a setting called {k}, which doesn't exist. It can use: {', '.join(s)}.")
        if k == "checks":
            for name, limits in v.items():
                if name not in CHECKS or not isinstance(limits, dict) or set(limits) - {"look", "stop"}:
                    raise Stop(f'{path.name}: check {name} isn\'t right. Use one of {", ".join(CHECKS)}, each like {{"look": 0.1, "stop": 0.3}}.')
                s[k][name].update(limits)
        else:
            s[k] = v
    for name, limits in s["checks"].items():
        if any(x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0) for x in limits.values()):
            raise Stop(f"The limits for {name} must be numbers of 0 or more, or null to switch one off.")
    if not all(isinstance(s[k], list) for k in ("key", "ignore", "planned")) or not isinstance(s["renamed"], dict):
        raise Stop('In the settings, key, ignore and planned are lists like ["SKU"], and renamed is a set like {"Old": "New"}.')
    for p in s["planned"]:
        try:
            p["change"] = float(str(p["change"]).rstrip("%")) / (100 if "%" in str(p["change"]) else 1)
            p["on"], p["column"] = date.fromisoformat(p["on"]), plain(p["column"])
        except (TypeError, KeyError, ValueError):
            raise Stop('A planned change needs a column, a change and a day, like {"column": "Price", "change": "+4%", "on": "2026-03-10"}.')
    return s


def load_history(path):
    try:
        h = json.loads(path.read_text(encoding="utf-8"))
        return h if isinstance(h["runs"], list) and isinstance(h["key"], list) else 1 / 0
    except FileNotFoundError:
        return {"key": [], "runs": []}
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        raise Stop(f"The history file {path.name} is damaged. Delete it to start a new one.")


def save_history(path, history):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(history), encoding="utf-8")
    for wait in (0.05, 0.2, 0.5, None):          # a virus scanner can hold a new file for a moment
        try:
            return os.replace(part, path)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def first_up(s):
    return s[:1].upper() + s[1:]


def tail(r):
    """How many of the last file's final rows are all missing today. Rows that belong to one closed store or group don't count."""
    gone, n = set(r.removed), 0
    while n < r.old.rows and r.old.rows - 1 - n in gone:
        n += 1
    group = n and all_are(r, r.removed[-n:], 0)
    return 0 if group and group[2] else n


def newest(col, today):
    """Days between today and the newest date in the column that isn't in the future."""
    days = [d[:10] for d in col.dates.values() if d[:10] <= today.isoformat()]
    return (today - date.fromisoformat(max(days))).days if days and not col.unsure else None


def measure(r, today, side=1):
    """The counts and totals for one file: side 1 is today's, 0 is the last one, which has nothing to be compared with."""
    table = (r.old, r.new)[side]
    out = {"day": today and today.isoformat(), "rows": table.rows, "columns": {}, "same": 0, "gone": 0, "tail": 0, "repeated": 0, "uneven": table.uneven}
    if side:
        out.update(same=int(r.same), gone=len(r.removed), tail=tail(r), repeated=r.repeats_today)
    for c, both in r.studied.items():
        a, b = both[0], both[side]
        one = out["columns"][c] = {"blank": b.blank, "number": b.as_number, "date": b.as_date, "changed": len(r.changes.get(c, ())) if side else 0, "new": 0}
        if side and a.kind == "text" and 1 < len(a.distinct) <= max(5, min(50, r.old.rows // 3)) and (c not in r.key or len(r.key) > 1):
            known = {v.strip() for v in a.distinct}
            one["new"] = sum(n for v, n in b.counts.items() if v.strip() and v.strip() not in known)
        if b.kind == "number" and c not in r.key and b.filled >= 5:            # a total of one or two rows would give the values away
            one["total"] = float(b.total())
        if b.kind == "date" and today:
            one["age"] = newest(b, today)
    return out


def month_end(d):
    """The last day of the month, or the Friday before when that's a weekend."""
    last = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return d == last or (last.weekday() > 4 and d == last - timedelta(days=last.weekday() - 4))


class Past:
    """What's usual, from files on the same weekday, at other month-ends, or just the last few."""

    def __init__(self, runs, last, today):
        self.runs = [x for x in runs if x["day"] < today.isoformat()][-90:]
        self.last, self.today = last, today
        self.enough = len(self.runs) >= 4

    def sets(self, get, col=None):
        """[(words, [figures])], best comparison first. One odd file among them hardly moves the middle figure."""
        start = max((n for n, x in enumerate(self.runs) if "*" in x["fresh"] or col in x["fresh"]), default=0)     # a new normal began here
        seen = [(date.fromisoformat(x["day"]), v) for x in self.runs[start:] if (v := get(x)) is not None]
        if len(seen) < 4:
            v = seen[-1][1] if seen else get(self.last)
            return [("the last file", [v])] if v is not None else []
        weekend = self.today.weekday() > 4
        alike = [(d, v) for d, v in seen if (d.weekday() > 4) == weekend]
        week = [v for d, v in alike if d.weekday() == self.today.weekday()][-5:]
        ends = [v for d, v in alike if month_end(d)][-3:] if month_end(self.today) else []
        if len(week) >= 3:
            out = [(f"the last {len(week)} {self.today:%A}s", week)]
        elif weekend and len(alike) >= 2:
            out = [("past weekends", [v for _, v in alike[-4:]])]
        else:
            out = [(f"the last {len(seen[-10:])} files", [v for _, v in seen[-10:]])]
        return out + ([("past month-ends", ends)] if ends else [])


def beyond(value, sets, limit, part=False, side=1):
    """Is it past the limit against every comparison? part: the limit is a share of the usual figure."""
    if limit is None or not sets:
        return False
    for _, figures in sets:
        m = median(figures)
        wobble = 3 * 1.4826 * median(abs(f - m) for f in figures)
        room = max(limit * abs(m) if part else limit, wobble)
        if (value - m) * side <= room + 1e-12:
            return False
    return True


def judge(r, runs, settings, today, old_day=None):
    """(verdict, [(check, level, reason)], today's measurements, notes, columns that start fresh)"""
    now, last = measure(r, today), measure(r, old_day, 0)
    past, limits, found, notes, fresh = Past(runs, last, today), settings["checks"], [], [], []
    title, share = r.title, lambda key: lambda x: x[key] / x["rows"]
    if not past.enough:
        notes.append(f"There {'is' if len(past.runs) == 1 else 'are'} only {many(len(past.runs), 'past file')} to learn from, so today's was mostly judged against the last one.")

    def check(name, value, sets, words, part=False, side=1, col=None):
        level = next((lv for lv, k in ((STOP, "stop"), (LOOK, "look")) if beyond(value, sets, limits[name][k], part, side)), None)
        if level:
            found.append((name, level, words, col))
        return level

    def column(col, key, per_row=True):
        return lambda x: x["columns"][col][key] / (x["rows"] if per_row else 1) if x["columns"].get(col, {}).get(key) is not None else None

    rows = past.sets(lambda x: x["rows"])
    usual = median(rows[0][1])
    for name, side, word in (("fewer_rows", -1, "fewer"), ("more_rows", 1, "more")):
        check(name, now["rows"], rows, f"{many(now['rows'], 'row')} today. {first_up(rows[0][0])} had {'about ' if len(rows[0][1]) > 1 else ''}{num(round(usual))}, so that's {abs(now['rows'] / usual - 1):.0%} {word}.", True, side)
    rows_off = bool(found)
    if r.new.cut:
        found.append(("cut_off", STOP, f"The file looks cut off: {r.new.cut}.", None))
    elif now["tail"] >= 3:
        check("cut_off", now["tail"] / r.old.rows, past.sets(share("tail")), f"The last {now['tail']:,} rows of the previous file are all missing, so today's may have been cut off.")
    if r.new.ends_clean is False and r.old.ends_clean and not r.new.cut:
        found.append(("cut_off", LOOK, "The file doesn't finish with a line break, and the last one did. Its final value may be cut short.", None))
    if not rows_off:
        check("ids_gone", now["gone"] / r.old.rows, past.sets(share("gone")), f"{now['gone']:,} of the last file's {r.old.rows:,} rows aren't in today's.")
    check("broken_lines", share("uneven")(now), past.sets(share("uneven")), f"{many(now['uneven'], 'line has', 'lines have')} more or fewer values than there are headings, so values may be in the wrong columns.")
    check("repeated_ids", share("repeated")(now), past.sets(share("repeated")), f"{many(now['repeated'], 'ID appears', 'IDs appear')} more than once today.")
    for c in r.lost_columns:
        maybe = next((n for lost, n, _ in r.renames if lost == c), None)
        check("missing_column", 1, [("", [0])], f"The column {title(c)} is missing." + (f" It may now be called {title(maybe)}." if maybe else ""), col=c)

    for c, one in now["columns"].items():
        a, b = r.studied[c]
        bad = check("went_blank", one["blank"] / now["rows"], past.sets(column(c, "blank"), c),
                    f"{title(c)}: {one['blank'] / now['rows']:.0%} of rows are blank today, against {median(past.sets(column(c, 'blank'), c)[0][1]):.0%} usually.", col=c)
        if b.filled and a.filled:
            def like(kind):
                return lambda x: x["columns"][c][kind] / f if c in x["columns"] and (f := x["rows"] - x["columns"][c]["blank"]) else None
            kind = max(("number", "date"), key=lambda k: abs(like(k)(now) - median(past.sets(like(k), c)[0][1])))
            was = median(past.sets(like(kind), c)[0][1])
            gap = like(kind)(now)
            bad = check("type_changed", gap, past.sets(like(kind), c), f"{title(c)}: {gap:.0%} of its values are {kind}s today, against {was:.0%} usually.", side=1 if gap > was else -1, col=c) or bad
        if one["new"] and not bad:
            bad = check("new_values", one["new"] / now["rows"], past.sets(column(c, "new"), c), f"{title(c)}: {many(one['new'], 'row holds', 'rows hold')} a value the last file didn't have.", col=c)
        changes = r.changes.get(c, [])
        found_move = same_move(changes) if changes else None
        plan = next((p for p in settings["planned"] if p["column"] == c and p["on"] == today), None)
        if plan:
            if found_move and found_move[2] is not None and abs(found_move[2] - plan["change"]) < 0.0006 and len(found_move[1]) >= 0.9 * len(changes):
                notes.append(f"{title(c)}: {many(len(found_move[1]), 'row')} went {found_move[0]}, which matches the change you planned for today.")
                fresh.append(c)
                continue
            found.append(("many_changed", LOOK, f"{title(c)}: a change of {move(plan['change'])} was planned for today, and that isn't what the file shows.", c))
            continue
        if bad:
            continue
        way = sum(ch.b > ch.a for ch in changes if type(ch.a) is type(ch.b)) / len(changes) if changes else 0
        alike = f" Most went {found_move[0]}." if found_move and len(found_move[1]) >= 0.8 * len(changes) else ""
        if changes and (past.enough or alike or len(changes) >= 20 and not 0.05 < way < 0.95):
            sets = past.sets(column(c, "changed"), c)
            check("many_changed", len(changes) / now["rows"], sets, f"{title(c)}: {len(changes):,} of {now['rows']:,} rows changed.{alike}"
                  + (f" Usually it's about {median(sets[0][1]):.0%}." if past.enough else "") + ' If that was planned, add it to "planned" in the settings.', col=c)
        if "total" in one:
            sets = past.sets(column(c, "total", False), c)
            if sets and (was := median(sets[0][1])):
                side = 1 if one["total"] > was else -1
                per_row = lambda x: x["columns"][c]["total"] / x["rows"] if x["columns"].get(c, {}).get("total") is not None else None
                if not rows_off or beyond(per_row(now), past.sets(per_row, c), limits["totals_moved"]["look"], True, side):
                    check("totals_moved", one["total"], sets, f"{title(c)}: the column adds up to {num(one['total'])}. {first_up(sets[0][0])} came to {'about ' if len(sets[0][1]) > 1 else ''}{num(was)}, so it's {move(one['total'] / was - 1)}.", True, side, col=c)

    dated = plain(settings["date_column"] or "")
    if dated and dated not in r.studied:
        raise Stop(f"The settings name {settings['date_column']} as the date column, but the files don't both have it.")
    for c, one in now["columns"].items():
        sets = past.sets(column(c, "age", False), c)
        if one.get("age") is not None and (c == dated or not dated and sets and median(sets[0][1]) <= 3):
            check("old_date", one["age"], [("", [0])] if c == dated and not past.enough else sets, f"{title(c)}: the newest date is {many(one['age'], 'day')} before today.", col=c)
    if r.same:
        often = max(mean(v) for v in ([x["same"] for x in past.runs[-30:]], *(v for _, v in past.sets(lambda x: x["same"])))) if past.enough else None      # five Mondays alone say too little
        level = LOOK if often is None else next((lv for lv, k in ((STOP, "stop"), (LOOK, "look")) if limits["stale"][k] is not None and often < limits["stale"][k] + (1e-9 if k == "stop" else 0)), None)
        if level and limits["stale"]["look" if level == LOOK else "stop"] is not None:
            found.append(("stale", level, f"Nothing has changed since the last file{', apart from the date' if r.rolled else ''}, so it may be an old copy."
                          + (f" Past files like it were unchanged {often:.0%} of the time." if often is not None else ""), None))
    found.sort(key=lambda x: -x[1])
    return max((f[1] for f in found), default=USE), found, now, notes, fresh
