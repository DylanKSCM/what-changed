import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from whatchanged import safe  # noqa: E402
from whatchanged.compare import compare  # noqa: E402
from whatchanged.job import run  # noqa: E402
from whatchanged.read import plain, read  # noqa: E402

HEAD = "SKU,Name,Price,Checked\n"


def put(folder, name, text):
    path = Path(folder) / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


def two(folder, before, today, key=("SKU",), **more):
    """Compare two pieces of CSV text."""
    return compare(read(put(folder, "before.csv", before)), read(put(folder, "today.csv", today)), [plain(k) for k in key], **more)


def cells(r):
    return {(c.id, col): (c.was, c.now) for col, rows in r.changes.items() for c in rows}


def names(r, side):
    return [(r.ids_old, r.ids_new)[side][n] for n in (r.removed, r.added)[side]]


def settings(**changes):
    s = safe.load_settings(None, ROOT / "settings.json")
    checks = changes.pop("checks", {})
    s.update(changes)
    for k, v in checks.items():
        s["checks"][k].update(v)
    return s


def items(n, price=lambda i: 10 + i % 7, start=0):
    """n lines of a price list."""
    return "SKU,Name,Group,Price\n" + "".join(f"A-{i:04d},Thing {i},{'North' if i % 4 else 'South'},{price(i):.2f}\n" for i in range(start, start + n))
