#!/usr/bin/env python3
"""Scores the tool on made-up file histories.

    python scoring/score.py                 the unseen set (about two minutes, using 3 processors)
    python scoring/score.py --tuning        the set the limits were chosen on
    python scoring/score.py --show          every mistake
    python scoring/score.py --speed         200,000 rows
"""
import argparse
import copy
import json
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scoring")]
import make  # noqa: E402
from whatchanged import report, safe  # noqa: E402
from whatchanged.compare import Ask, find_key  # noqa: E402
from whatchanged.job import run  # noqa: E402
from whatchanged.read import Stop, plain, read  # noqa: E402

LEARNED = 20        # ordinary days are scored once there are this many files to learn from


def says(v):
    """A true value in the form the tool should have understood it as."""
    return v.isoformat() if isinstance(v, date) else v


def same_changes(result, wanted, keys):
    """Does the tool's answer match what really changed, row for row and value for value?"""
    added, removed, cells = wanted
    order = [result.key.index(plain(k)) for k in keys]
    name = lambda i: (i,) if isinstance(i, str) else tuple(i[n] for n in order)
    got = {(name(c.id), col): (c.a, c.b) for col, rows in result.changes.items() for c in rows}
    want = {(k, plain(c)): (says(a), says(b)) for (k, c), (a, b) in cells.items()}
    return Counter(name(result.ids_new[n]) for n in result.added) == added and Counter(name(result.ids_old[n]) for n in result.removed) == removed and got == want and not result.repeated


def one(job):
    """One history: every ordinary day, then the last day with its event."""
    event, kind, seed = job
    rng = random.Random(f"{event}/{kind}/{seed}")
    base = safe.load_settings(None, ROOT / "settings.json")
    base["key"] = make.KEYS[kind]
    out = {"job": job, "days": 0, "exact": 0, "alarms": [], "inexact": []}
    with TemporaryDirectory(dir=TMP) as tmp:
        tmp = Path(tmp)
        day = make.last_day(event, kind, rng)
        days = make.days_before(day, kind)
        w = make.World(kind, rng, days[0])
        states, last = [dict(w.rows)], make.write(tmp / f"list_{days[0]}.csv", kind, w.rows, rng, make.STYLE)
        for n, d in enumerate(days[1:], 1):
            w.step(d)
            path = make.write(tmp / f"list_{d}.csv", kind, w.rows, rng, make.STYLE)
            r = run(last, path, base, tmp / "h", "list")
            out["days"] += 1
            if same_changes(r.result, make.truth(states[-1], w.rows), make.KEYS[kind]):
                out["exact"] += 1
            else:
                out["inexact"].append(str(d))
            if n >= LEARNED:
                out["alarms"].append((r.verdict, [t for _, _, t, _ in r.reasons], str(d)))
            states.append(dict(w.rows))
            last = path
        try:                                            # would it have found the ID by itself?
            found = find_key(read(tmp / f"list_{days[-2]}.csv"), read(last), [], [])[0]
            out["id"] = "found" if sorted(found) == sorted(map(plain, make.KEYS[kind])) else "wrong"
        except Ask:
            out["id"] = "asked"
        w.step(day)
        rows, extra, style, planned, after = make.plant(event, w, rng, states)
        path = make.write(tmp / f"list_{day}.csv", kind, rows, rng, style, extra)
        out["size"] = w.size
        if after:
            raw = path.read_bytes()
            path.write_bytes(raw[:int(len(raw) * after[1])])
        settings = copy.deepcopy(base)
        if planned:
            (tmp / "own.json").write_text(json.dumps({"planned": planned}))
            settings["planned"] = safe.load_settings(tmp / "own.json", ROOT / "settings.json")["planned"]
        try:
            r = run(last, path, settings, tmp / "h", "list")
            out["verdict"], out["why"] = r.verdict, [t for _, _, t, _ in r.reasons]
            out["last_exact"] = None if after else same_changes(r.result, make.truth(states[-1], rows, extra), make.KEYS[kind])
        except Stop as e:
            out["verdict"], out["why"], out["last_exact"] = 3, [str(e)], None
    return out


def jobs(tuning, first):
    kinds = ["prices", "stock", "orders"] if tuning else list(make.KEYS)
    seeds = range(2) if tuning else range(first, first + 2)
    return [(event, kind, s) for group in (make.PROBLEMS, make.FINE) for event, fit in group.items() for kind in kinds if kind in fit for s in seeds]


def speed():
    rng = random.Random(1)
    with TemporaryDirectory(dir=TMP) as tmp:
        tmp = Path(tmp)
        rows = {(f"P-{n:06d}",): {"Description": f"{rng.choice(make.WORDS)} {rng.choice(make.THINGS)} {n}", "Group": rng.choice(make.GROUPS), "Unit Price": make.cents(rng, 200, 90000),
                                  "On Hand": Decimal(rng.randint(0, 500)), "Checked": date(2026, 1, 1 + rng.randint(0, 27))} for n in range(200_000)}
        new = {k: {**r, "Unit Price": r["Unit Price"] * 2} if rng.random() < 0.05 else r for k, r in rows.items() if rng.random() > 0.01}
        for xlsx in (False, True):
            style = {**make.STYLE, "xlsx": xlsx}
            a, b = (make.write(tmp / f"big_2026-03-0{n}.csv", "prices", x, rng, style) for n, x in ((2, rows), (3, new)))
            start = time.perf_counter()
            d = run(a, b, safe.load_settings(None, ROOT / "settings.json"), tmp / f"h{xlsx}")
            report.write_page([d], tmp / "p.html")
            report.write_csv([d], tmp / "c.csv")
            print(f"200,000 rows, 6 columns, {'Excel' if xlsx else 'CSV'}: {time.perf_counter() - start:.1f} seconds. Exactly right: {same_changes(d.result, make.truth(rows, new), ['SKU'])}")


def show(results, detail):
    table = defaultdict(list)
    for r in results:
        table[r["job"][0]].append(r)
    problems, fine = ([r for r in results if r["job"][0] in group] for group in (make.PROBLEMS, make.FINE))
    print(f"{len(results)} made-up histories: {len(problems)} end with a problem, {len(fine)} with something harmless.\n")
    print(f"{'Problem on the last day':<38}{'Caught':>10}{'Of those, dont use it':>24}")
    for event in make.PROBLEMS:
        rows = table[event]
        print(f"{event:<38}{sum(r['verdict'] > 0 for r in rows):>4} of {len(rows):<3}{sum(r['verdict'] > 1 for r in rows):>15}")
    print(f"{'All':<38}{sum(r['verdict'] > 0 for r in problems):>4} of {len(problems):<3}{sum(r['verdict'] > 1 for r in problems):>15}")
    for low, high, words in ((0, 0.1, "Touching under 10% of rows"), (0.1, 0.3, "10% to 30%"), (0.3, 2, "Over 30%")):
        rows = [r for r in problems if r["size"] is not None and low <= r["size"] < high]
        print(f"{words:<38}{sum(r['verdict'] > 0 for r in rows):>4} of {len(rows):<3}{sum(r['verdict'] > 1 for r in rows):>15}")
    print(f"\n{'Harmless on the last day':<38}{'False alarms':>14}")
    for event in make.FINE:
        rows = table[event]
        print(f"{event:<38}{sum(r['verdict'] > 0 for r in rows):>4} of {len(rows)}")
    print(f"{'All':<38}{sum(r['verdict'] > 0 for r in fine):>4} of {len(fine)}\n")
    plain_days = [a for r in results for a in r["alarms"]]
    print(f"False alarms on the ordinary days before that: {sum(a[0] > 0 for a in plain_days)} of {len(plain_days):,}")
    known = [r for r in results if r["last_exact"] is not None]
    print(f"Changes found exactly: {sum(r['exact'] for r in results) + sum(r['last_exact'] for r in known):,} of {sum(r['days'] for r in results) + len(known):,} comparisons "
          f"({sum(r['last_exact'] for r in known)} of {len(known)} last days; files cut mid-line aren't counted, because their last row is half there)")
    ways = Counter(r["id"] for r in results)
    print(f"ID columns, when not told: found {ways['found']}, asked {ways['asked']}, wrong {ways['wrong']}")
    if detail:
        for r in results:
            bad = r["job"][0] in make.PROBLEMS
            if bad != (r["verdict"] > 0):
                print("MISSED" if bad else "FALSE ALARM", *r["job"], r["size"] and f"{r['size']:.0%} of rows", r["why"])
            if r["last_exact"] is False or r["inexact"]:
                print("NOT EXACT", *r["job"], r["last_exact"], r["inexact"][:3])
            for v, why, d in r["alarms"]:
                if v:
                    print("FALSE ALARM on an ordinary day", *r["job"], d, why)


TMP = None


def start(folder):
    global TMP
    TMP = folder


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tuning", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--first", type=int, default=1000, help="another number makes another unseen set")
    ap.add_argument("--speed", action="store_true")
    ap.add_argument("--tmp", help="folder for the made-up files")
    a = ap.parse_args()
    start(a.tmp)
    if a.speed:
        speed()
    else:
        with ProcessPoolExecutor(3, initializer=start, initargs=(a.tmp,)) as pool:
            show(list(pool.map(one, jobs(a.tuning, a.first), chunksize=2)), a.show)
