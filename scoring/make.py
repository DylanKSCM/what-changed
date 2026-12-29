"""Makes up lists that change day by day, then plants a problem, or something that only looks like one, on the last day.

Written apart from the tool: what truly changed is worked out here from the made-up records, never by the tool's own code.
"""
import csv
import random
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

GROUPS = ["Kitchen", "Lighting", "Bedding", "Garden", "Storage", "Office"]
WORDS = "Oak Slate Ivory Copper Moss Navy Sand Birch Coral Fern Dune Plum Pearl Rust Amber Cedar".split()
THINGS = "Mug Lamp Pillow Planter Basket Tray Stool Clock Crate Lantern Quilt Trowel".split()
PLACES = "Elm Street,Mill Lane,Harbor Road,Station Row,Garden Court,Hilltop,Old Bridge,Market Square,Orchard Way,Quarry Road,Lakeview,Foundry Yard,Canal Side,Windmill Hill".split(",")
KEYS = {"prices": ["SKU"], "stock": ["Store", "SKU"], "orders": ["Order No"], "stores": ["Store ID"], "agreement": ["Customer", "Item"]}
MONEY = {"prices": "Unit Price", "stock": "Unit Cost", "orders": "Value", "stores": "Square Feet", "agreement": "Agreed Price"}
LABEL = {"prices": "Group", "stock": "Group", "orders": "Status", "stores": "Region", "agreement": "Terms"}
PROBLEMS = {"cut mid-line": KEYS, "cut between lines": KEYS, "rows missing": KEYS, "rows doubled": KEYS, "same file again": ["prices", "stock", "orders"],
            "old file again": ["stock", "orders"], "column went blank": KEYS, "column turned to text": KEYS, "column missing": KEYS, "labels replaced": KEYS,
            "numbers 10 or 100 times too big": KEYS, "unplanned price change": ["prices", "stock", "agreement"], "IDs lost their format": KEYS}
FINE = {"ordinary day": KEYS, "weekend dip": ["orders"], "planned price rise": ["prices", "agreement"], "small price rise in one group": ["prices", "stock"],
        "a store or customer closed": ["stock", "agreement", "stores"], "month-end spike": ["orders"], "reordered and reformatted": KEYS,
        "nothing changed, as often happens": ["stores", "agreement"], "new group added": ["prices", "stock"], "a few IDs renamed": ["prices", "stores", "orders"]}


def cents(rng, low, high):
    return Decimal(rng.randint(low, high)) / 100


class World:
    """One made-up list. rows: {ID: {column: value}}"""

    def __init__(self, kind, rng, day):
        self.kind, self.rng, self.day, self.next = kind, rng, day, 1
        self.rows = {}
        size = {"prices": rng.randint(150, 500), "orders": rng.randint(150, 350), "stores": rng.randint(40, 120)}.get(kind, 0)
        self.items = {f"{rng.choice('ABCD')}{n:04d}": (rng.choice(GROUPS[:5]), cents(rng, 200, 9000)) for n in range(rng.randint(15, 30))}
        self.places = rng.sample(PLACES, 12)
        self.usual, self.quiet, self.pace = size, rng.uniform(0.35, 0.6), rng.uniform(0.01, 0.05)
        if kind in ("stock", "agreement"):
            for p in self.places:
                for i in self.items:
                    if rng.random() < 0.9:
                        self.rows[(p, i)] = self.new((p, i))
        else:
            for _ in range(size):
                self.add()

    def add(self):
        n, self.next = self.next, self.next + 1
        key = {"prices": f"P-{n:05d}", "orders": f"{70000 + n}", "stores": f"{n:04d}"}[self.kind]
        self.rows[(key,)] = self.new((key,))

    def new(self, key):
        r = self.rng
        if self.kind == "prices":
            return {"Description": f"{r.choice(WORDS)} {r.choice(THINGS)}", "Group": r.choice(GROUPS[:5]), "Unit Price": cents(r, 200, 150000), "Pack Size": Decimal(r.choice([1, 6, 12])), "Status": "Active"}
        if self.kind == "stock":
            return {"Group": self.items[key[1]][0], "On Hand": Decimal(r.randint(0, 60)), "Unit Cost": self.items[key[1]][1], "As Of": self.day}
        if self.kind == "orders":
            ordered = self.day - timedelta(r.choice([0, 0, 1, 2, 3, 5, 9]))
            return {"Customer": r.choice(self.places), "Ordered": ordered, "Due": ordered + timedelta(r.randint(7, 30)), "Quantity": Decimal(r.randint(1, 40)), "Value": cents(r, 2000, 400000), "Status": r.choice(["Open", "Open", "Picking", "Waiting"])}
        if self.kind == "stores":
            return {"Store Name": f"{r.choice(PLACES)} {r.choice(WORDS)}", "Region": r.choice(["North", "South", "East", "West"]), "Opens": r.choice(["7:00", "8:00", "9:00"]), "Square Feet": Decimal(r.randint(900, 5200)), "Opened": date(2010, 1, 1) + timedelta(r.randint(0, 5000))}
        return {"Agreed Price": (self.items[key[1]][1] * Decimal(r.randint(80, 97)) / 100).quantize(Decimal("0.01")), "Discount": Decimal(r.randint(0, 20)) / 100, "Terms": r.choice(["Standard", "Contract", "Promo"]), "Valid To": date(2026, 12, 31)}

    def change(self, col, n, f):
        for k in self.rng.sample(sorted(self.rows), min(n, len(self.rows))):
            self.rows[k] = {**self.rows[k], col: f(self.rows[k][col])}

    def step(self, day):
        """One ordinary day."""
        r, self.day = self.rng, day
        nudge = lambda v: max(Decimal("0.05"), (v * Decimal(r.randint(90, 112)) / 100).quantize(Decimal("0.01")))
        few = max(1, round(len(self.rows) * self.pace * r.uniform(0.5, 1.5)))
        if self.kind == "orders":
            last = day.weekday() < 5 and (day + timedelta(3 if day.weekday() == 4 else 1)).month != day.month      # the last working day
            want = self.usual * (0.6 if day.weekday() > 4 else 1) * (1.6 if last else 1) * r.uniform(0.95, 1.05)
            for k in r.sample(sorted(self.rows), round(len(self.rows) * r.uniform(0.1, 0.18))):
                del self.rows[k]
            while len(self.rows) > want:
                del self.rows[r.choice(sorted(self.rows))]
            while len(self.rows) < want:
                self.add()
            self.change("Status", few * 3, lambda v: r.choice(["Open", "Picking", "Waiting"]))
        elif self.kind == "stock":
            self.change("On Hand", round(len(self.rows) * r.uniform(0.3, 0.45)), lambda v: max(Decimal(0), v + r.randint(-4, 3)) if v > 3 else v + r.choice([0, 12, 24]))
            self.change("Unit Cost", few // 4, nudge)
            for k in self.rows:
                self.rows[k] = {**self.rows[k], "As Of": day}
        elif self.kind == "prices":
            self.change("Unit Price", few, nudge)
            self.change("Status", r.randint(0, 2), lambda v: "Ending")
            for _ in range(r.randint(0, 3)):
                self.add()
            for k in r.sample(sorted(self.rows), r.randint(0, 2)):
                del self.rows[k]
        elif r.random() > self.quiet:
            self.change("Opens", r.randint(1, 2), lambda v: r.choice(["6:30", "7:30", "10:00"])) if self.kind == "stores" else self.change("Agreed Price", few, nudge)


STYLE = {"number": "plain", "date": "%Y-%m-%d", "heads": str, "columns": None, "shuffle": False, "xlsx": False, "sep": ","}


def text(v, style):
    if isinstance(v, date):
        return v.strftime(style["date"])
    if isinstance(v, Decimal):
        places = max(0, -v.as_tuple().exponent)
        return {"plain": str(v), "commas": f"{v:,.{max(2, places)}f}", "money": f"${v:,.{max(2, places)}f}", "short": f"{v.normalize():f}"}[style["number"]]
    return v


def write(path, kind, rows, rng, style, extra=()):
    """rows: {ID: record}; extra: more records to put after them. Returns the file's path."""
    listed = list(rows.items()) + list(extra)
    if style["shuffle"]:
        rng.shuffle(listed)
    cols = KEYS[kind] + [c for c in listed[0][1]]
    order = rng.sample(cols, len(cols)) if style["shuffle"] else cols
    grid = [[{**dict(zip(KEYS[kind], k)), **rec}[c] for c in order] for k, rec in listed]
    heads = [style["heads"](c) for c in order]
    if style["xlsx"]:
        import openpyxl
        book = openpyxl.Workbook()
        book.active.append(heads)
        for row in grid:
            book.active.append([float(v) if isinstance(v, Decimal) else v for v in row])
        path = path.with_suffix(".xlsx")
        book.save(path)
        return path
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter=style["sep"]).writerows([heads] + [[text(v, style) for v in row] for row in grid])
    return path


def truth(old, new, extra=()):
    """What really changed between two sets of records. As Of dates move on every row, so they're left out."""
    added = Counter(k for k in new if k not in old) + Counter(k for k, _ in extra)
    removed = Counter(k for k in old if k not in new)
    cells = {(k, c): (old[k][c], new[k][c]) for k in new if k in old for c in new[k] if c in old[k] and c != "As Of" and new[k][c] != old[k][c]}
    return added, removed, cells


def plant(name, w, rng, states):
    """Changes the last day. Returns (records, extra copies, style, settings, what to do to the finished file)"""
    rows, style, extra, planned, after = dict(w.rows), dict(STYLE), [], [], None
    keys, money, label = list(rows), MONEY[w.kind], LABEL[w.kind]
    w.size = None           # the share of rows the problem touches

    def some(low, high):
        w.size = rng.choice([rng.uniform(low, 0.1), rng.uniform(0.1, 0.3), rng.uniform(0.3, high)])         # as many small ones as large
        return rng.sample(keys, max(1, round(len(keys) * w.size)))

    def put(chosen, col, f):
        for k in chosen:
            rows[k] = {**rows[k], col: f(rows[k][col])}
    if name == "cut mid-line":
        some(0.01, 0.7)
        after = ("bytes", 1 - w.size)
    elif name == "cut between lines":
        rows = dict(list(rows.items())[:-len(some(0.01, 0.7))])
    elif name == "rows missing":
        for k in some(0.02, 0.6):
            del rows[k]
    elif name == "rows doubled":
        extra = [(k, rows[k]) for k in some(0.01, 1)]
    elif name == "same file again":
        rows = dict(states[-1])
    elif name == "old file again":
        rows = dict(states[-rng.randint(3, 12)])
    elif name == "column went blank":
        put(some(0.02, 1), rng.choice([money, label]), lambda v: "")
    elif name == "column turned to text":
        bad = rng.choice(["#N/A", "#REF!", "see note", "TBC"])
        put(some(0.02, 1), money, lambda v: bad)
    elif name == "column missing":
        gone = rng.choice([money, label])
        rows = {k: {c: v for c, v in rec.items() if c != gone} for k, rec in rows.items()}
    elif name == "labels replaced":
        codes = {v: str(n) if rng.random() < 0.3 else f"{v[:2].upper()}{n}" for n, v in enumerate(sorted({rec[label] for rec in rows.values()}), 1)}
        put(some(0.02, 1), label, codes.get)
    elif name == "numbers 10 or 100 times too big":
        times = rng.choice([10, 100])
        put(some(0.01, 0.6), money, lambda v: v * times)
    elif name in ("unplanned price change", "planned price rise"):
        pct = Decimal(rng.choice([2, 3, 4, 5, 7, 9]) * (1 if name[0] == "p" or rng.random() < 0.6 else -1))
        put(some(0.05, 1) if name[0] == "u" else keys, money, lambda v: (v * (1 + pct / 100)).quantize(Decimal("0.01")))
        if name[0] == "p":
            planned = [{"column": money, "change": f"{pct:+}%", "on": w.day.isoformat()}]
    elif name == "small price rise in one group":
        group = rng.choice(GROUPS[:5])
        put([k for k in keys if rows[k]["Group"] == group], money, lambda v: (v * Decimal("1.03")).quantize(Decimal("0.01")))
    elif name == "IDs lost their format":
        lose = (lambda i: i.replace("-", "").lower()) if w.kind != "stores" else lambda i: i.lstrip("0")
        if w.kind == "orders":
            lose = lambda i: f"SO-{i}"
        rows = {k[:-1] + (lose(k[-1]),): rec for k, rec in rows.items()}
    elif name == "a store or customer closed":
        gone = rng.choice(w.places)
        rows = {k: rec for k, rec in rows.items() if k[0] != gone} if w.kind != "stores" else {k: rec for k, rec in rows.items() if k != keys[7]}
    elif name == "reordered and reformatted":
        style = {"number": rng.choice(["commas", "money", "short"]), "date": rng.choice(["%m/%d/%Y", "%d-%b-%Y", "%d/%m/%Y"]), "columns": None, "shuffle": True,
                 "heads": rng.choice([str.upper, str.lower, lambda h: f"  {h} "]), "xlsx": rng.random() < 0.3, "sep": rng.choice([",", ";", "\t"])}
    elif name == "nothing changed, as often happens":
        rows = dict(states[-1])
    elif name == "new group added":
        for n in range(round(len(rows) * rng.uniform(0.03, 0.08))):
            k = (w.places[n % 12], f"Z{n:04d}") if w.kind == "stock" else (f"P-9{n:04d}",)
            rows[k] = {**rows[rng.choice(keys)], "Group": "Office"}
    elif name == "a few IDs renamed":
        for k in rng.sample(keys, 3):
            rows[(k[0] + "7",)] = rows.pop(k)
    return rows, extra, style, planned, after


def last_day(name, kind, rng):
    """A day that suits the event, with six and a half weeks of history before it."""
    if name == "month-end spike":
        return date(2026, 3, 31)
    day = date(2026, 2, 16) + timedelta(rng.randint(0, 38))
    if name == "weekend dip":
        return day + timedelta((5 - day.weekday()) % 7 + rng.randint(0, 1))
    return day if kind in ("stock", "orders") or day.weekday() < 5 else day - timedelta(2)


def days_before(day, kind):
    first = day - timedelta(45)
    return [d for n in range((day - first).days) if (d := first + timedelta(n)).weekday() < 5 or kind in ("stock", "orders")]
