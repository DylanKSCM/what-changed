"""Makes up a supplier price list and a store list over three weeks, with a few bad mornings among them."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

GROUPS = ["Kitchen", "Lighting", "Bedding", "Garden", "Storage"]
THINGS = {"Kitchen": ["Mug", "Skillet", "Teapot", "Cutting Board"], "Lighting": ["Desk Lamp", "Lantern", "Wall Light", "Bulb Pack"],
          "Bedding": ["Pillow", "Quilt", "Sheet Set", "Blanket"], "Garden": ["Planter", "Trowel", "Hose Reel", "Bird Feeder"],
          "Storage": ["Basket", "Shelf Bin", "Coat Rack", "Crate"]}
LOOKS = ["Oak", "Slate", "Ivory", "Copper", "Moss", "Navy", "Sand", "Charcoal", "Birch", "Coral", "Fern", "Dune", "Plum", "Pearl", "Rust"]
STREETS = ["Elm Street", "Mill Lane", "Harbor Road", "Station Row", "Garden Court", "Hilltop", "Old Bridge", "Market Square", "Orchard Way", "Quarry Road", "Lakeview", "Foundry Yard"]
DAY = date(2026, 3, 2)          # a Monday


def save(folder, name, day, rows):
    path = folder / f"{name}_{day}.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)
    return path


def make(folder):
    """Returns {list name: [files, oldest first]}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    items = [[f"HG-{1000 + n}", f"{look} {thing}", g, rng.randint(300, 9000) / 100, rng.choice([1, 6, 12]), "Active"]
             for n, (g, thing, look) in enumerate((g, t, look) for g in GROUPS for t in THINGS[g] for look in LOOKS)]
    stores = [[f"S{101 + n}", s, rng.choice(["North", "South", "East"]), f"{rng.choice([7, 8, 9])}:00", rng.randint(9, 40) * 100, "Open"] for n, s in enumerate(STREETS * 4)]
    for n, s in enumerate(stores):
        s[1] += ["", " North", " Annex", " Plaza"][n // len(STREETS)]
    prices_head = ["SKU", "Description", "Group", "Unit Price", "Pack Size", "Status"]
    stores_head = ["Store ID", "Store Name", "Region", "Opens", "Square Feet", "Status"]
    prices, lists, days = [], [], [DAY + timedelta(n) for n in range(19) if (DAY + timedelta(n)).weekday() < 5]
    for n, day in enumerate(days):
        if n:                                                       # an ordinary day: a few of everything
            for i in rng.sample(items, rng.randint(2, 9)):
                i[3] = round(i[3] * (1 + rng.choice([-0.08, -0.05, 0.03, 0.06, 0.1])), 2)
            rng.choice(items)[5] = "Discontinued"
            items.append([f"HG-{1300 + n}", f"{rng.choice(LOOKS)} {rng.choice(['Tray', 'Stool', 'Clock'])}", rng.choice(GROUPS), rng.randint(500, 6000) / 100, 6, "Active"])
            items.pop(rng.randrange(200))
            for s in rng.sample(stores, 1 if n < 12 else 2):
                s[3] = f"{rng.choice([6, 10])}:30"
        if n == 12:                                                 # Wednesday: a quiet 4% on every price
            for i in items:
                i[3] = round(i[3] * 1.04 + 1e-9, 2)
        if n == 13:
            stores.pop(20)
            stores[5][0] = "S206"
        shown = [prices_head] + [[*i[:3], f"{i[3]:.2f}", *i[4:]] for i in items]
        prices.append(save(folder, "supplier_prices", day, shown))
        lists.append(save(folder, "store_list", day, [stores_head] + stores))
        if n == 13:                                                 # Thursday: the price list stops part way
            text = prices[-1].read_text(encoding="utf-8")
            prices[-1].write_text(text[:int(len(text) * 0.62)], encoding="utf-8")
        if n == 14:                                                 # Friday: last night's store list, sent again
            lists[-1].write_bytes(lists[-2].read_bytes())
    return {"supplier_prices": prices, "store_list": lists}
