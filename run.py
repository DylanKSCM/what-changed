#!/usr/bin/env python3
"""Compare today's file with the last one, and say whether it looks safe to use.

    python run.py                                 a demo on made-up files
    python run.py LAST_FILE TODAYS_FILE           your own CSV or Excel files
    python run.py OLDEST ... LAST TODAY           earlier files teach it what's usual

Ends with 0 (use it), 1 (look first), 2 (don't use it) or 3 (couldn't compare, with the reason).
"""
import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

from whatchanged import demo, report, safe
from whatchanged.job import day_in, list_name, run
from whatchanged.read import Stop

HERE = Path(__file__).resolve().parent


def pair(text, what):
    left, eq, right = text.partition("=")
    if not (eq and left.strip() and right.strip()):
        raise Stop(f'{what} looks like "Old name=New name".')
    return left.strip(), right.strip()


def show(d):
    print(f"\n{d.day:%a} {d.day.day} {d.day:%b}  {d.result.new.name}: {safe.VERDICT[d.verdict].upper()}")
    for _, _, text, _ in d.reasons:
        print(f"    ! {text}")
    for g in d.groups[:8]:
        print(f"      {g.text}")
    for a, b, why in d.result.renames:
        print(f"    ? {d.result.title(a)} may have been renamed {d.result.title(b)}: {why}.")
    if d.result.new_ids:
        print(f"    ? {len(d.result.new_ids):,} of the added rows may be old ones under a new ID.")
    if not d.groups:
        print("      No rows changed.")


def try_demo(out, settings):
    folder = out / "demo"
    shutil.rmtree(folder, ignore_errors=True)
    done = []
    for name, files in demo.make(folder / "files").items():
        last = files[0]
        for today in files[1:]:
            d = run(last, today, settings, folder / "history", name)
            done.append(d)
            if d.verdict < safe.STOP:                # tomorrow is compared with the last good file
                last = today
    return [d for d in done if d.day.isoformat() >= "2026-03-17"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--key", help='the ID column, or columns: "Customer,Item"')
    ap.add_argument("--ignore", action="append", default=[], metavar="COLUMN", help="never read into the comparison, shown or stored")
    ap.add_argument("--renamed", action="append", default=[], metavar="OLD=NEW")
    ap.add_argument("--sheet", help="which sheet of an Excel file")
    ap.add_argument("--name", help="what to call this list, so it gets its own history")
    ap.add_argument("--date", help="today's date, if it isn't in the file's name: 2026-03-02")
    ap.add_argument("--accept", action="store_true", help="this file is right: learn what's usual again from here")
    ap.add_argument("--settings", type=Path, help="one list's own settings, on top of settings.json")
    ap.add_argument("--out", type=Path, default=HERE / "output")
    ap.add_argument("--history", type=Path, default=HERE / "history")
    a = ap.parse_args(argv)
    try:
        s = safe.load_settings(a.settings, HERE / "settings.json")
        s["key"] = [k.strip() for k in a.key.split(",") if k.strip()] if a.key else s["key"]
        s["ignore"], s["sheet"] = s["ignore"] + a.ignore, a.sheet or s["sheet"]
        s["renamed"].update(pair(x, "--renamed") for x in a.renamed)
        try:
            day = date.fromisoformat(a.date) if a.date else None
        except ValueError:
            raise Stop("--date looks like 2026-03-02.")
        if len(a.files) == 1:
            raise Stop("Give two files: the last one, then today's.")
        if a.files:
            name = a.name or list_name(a.files[-1])
            if len(a.files) > 2 and not all(day_in(f.name) for f in a.files[1:-1]):
                raise Stop("Earlier files need a date in their names, like prices_2026-03-02.csv.")
            for last, today in zip(a.files, a.files[1:-1]):
                run(last, today, s, a.history, name)
            done = [run(*a.files[-2:], s, a.history, name, day, a.accept)]
        else:
            done = try_demo(a.out, s)
        a.out.mkdir(parents=True, exist_ok=True)
        report.write_page(done, a.out / "what_changed.html")
        report.write_csv(done, a.out / "changes.csv")
    except Stop as e:
        print(f"Stopped: {e}")
        return 3
    except PermissionError as e:
        print(f"Stopped: {Path(e.filename).name} is open in another program. Close it and try again.")
        return 3
    for d in done:
        show(d)
    print(f"\nOpen {a.out / 'what_changed.html'}\nEvery change is also in {a.out / 'changes.csv'}")
    return done[-1].verdict if a.files else 0


if __name__ == "__main__":
    sys.exit(main())
