"""One comparison from start to finish: read both files, compare, judge, and remember the counts."""
import re
from collections import namedtuple
from datetime import date
from pathlib import Path

from . import safe
from .compare import compare
from .groups import groups
from .read import Stop, plain, read

Done = namedtuple("Done", "name day result groups verdict reasons notes now runs limits")
DATED = re.compile(r"(20\d\d)[-_. ]?(\d\d)[-_. ]?(\d\d)")


def day_in(name):
    m = DATED.search(name)
    try:
        return date(*map(int, m.groups())) if m else None
    except ValueError:
        return None


def list_name(path):
    """prices_2026-03-02.csv and prices_2026-03-03.csv are both the list called prices."""
    return re.sub(r"[^\w-]+", "_", DATED.sub("", Path(path).stem)).strip("_- ").lower() or "list"


def run(last, today, settings, history_folder, name=None, day=None, accept=False):
    name = re.sub(r"[^\w-]+", "_", name).lower() if name else list_name(today)
    day = day or day_in(Path(today).name) or date.today()
    if {plain(k) for k in settings["key"]} & {plain(k) for k in settings["ignore"]}:
        raise Stop("The ID column is also on the ignore list. It has to be one or the other.")
    old, new = (read(p, settings["ignore"], settings["sheet"]) for p in (last, today))
    path = Path(history_folder) / f"{name}.json"
    history = safe.load_history(path)
    known = set(history["runs"][-1]["columns"]) if history["runs"] else set()
    if known and len(known & set(old.columns)) * 2 < len(known):
        raise Stop(f"The history called {name} belongs to a file with other columns. Give this list its own with --name \"SOMETHING\"")
    result = compare(old, new, [plain(k) for k in settings["key"]], history["key"], {plain(k): plain(v) for k, v in settings["renamed"].items()}, settings["day_first"])
    verdict, reasons, now, notes, fresh = safe.judge(result, history["runs"], settings, day, day_in(Path(last).name))
    result.notes = notes + result.notes
    if accept:
        result.notes.insert(0, "You accepted this file, so what's usual is learned afresh from here.")
    now.update(verdict=safe.USE if accept else verdict, fresh=["*"] if accept else fresh)
    before = [x for x in history["runs"] if x["day"] < now["day"]]
    after = [x for x in history["runs"] if x["day"] > now["day"]]
    safe.save_history(path, {"key": result.key, "runs": (before + [now] + after)[-400:]})
    return Done(name, day, result, groups(result), verdict, reasons, result.notes, now, len(before), settings["checks"])
