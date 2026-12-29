"""One page and one CSV that say what changed and whether today's file looks safe to use."""
import csv
import re
from html import escape
from pathlib import Path

from .compare import show_id
from .groups import figures, many
from .safe import CHECKS, LOOK, STOP, USE, VERDICT

PAGE = Path(__file__).resolve().parent / "page"
PILL = {USE: "ok", LOOK: "look", STOP: "stop"}
SHOWN = 100         # rows of detail on the page for each group; the CSV has them all


def first(d):
    """The first reason for the verdict, or a short summary."""
    return d.reasons[0][2].split(" If that was")[0] if d.reasons else short(d.result)


def e(v, most=80):
    s = " ".join(str(v).split())
    return escape(s if len(s) <= most else s[:most - 1] + "\u2026")


def pill(level):
    return f"<span class='pill {PILL[level]}'>{VERDICT[level]}</span>"


def table(head, rows, right=()):
    cell = lambda n, c: f"<td class='{'ar' if n in right else 'nc'}'>{c}</td>"
    return "<div class='tw' tabindex='0'><table><thead><tr>" + "".join(f"<th{' class=ar' if n in right else ''}>{h}</th>" for n, h in enumerate(head)) + "</tr></thead><tbody>" \
        + "".join("<tr>" + "".join(cell(n, c) for n, c in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table></div>"


def fold(title, n, body):
    return f"<details><summary>{title}{f' <span>{n}</span>' if n != '' else ''}</summary>{body}</details>"


def percent(c):
    f = figures([c])
    return f"{(f[0][2] / f[0][1] - 1) * 100:+.1f}%" if f and f[0][1] else ""


def group_block(r, g):
    if not g.rows:
        return f"<p class='line'>{e(g.text, 400)}</p>"
    more = f"<p class='sum'>The first {SHOWN} of {len(g.rows):,}. The rest are in the CSV.</p>" if len(g.rows) > SHOWN else ""
    key = " / ".join(e(r.title(k)) for k in r.key)
    if g.kind == "changed":
        numbers = bool(figures(g.rows))
        body = table([key, "Last file", "Today", "Change"][:3 + numbers], [(e(show_id(c.id)), e(c.was) or "(blank)", e(c.now) or "(blank)", percent(c))[:3 + numbers] for c in g.rows[:SHOWN]], (1, 2, 3) if numbers else ())
    else:
        t, names = (r.old, r.ids_old) if g.kind == "removed" else (r.new, r.ids_new)
        cols = [c for c in t.columns if c not in r.key and c not in r.rolled][:4]
        body = table([key] + [e(t.titles[c]) for c in cols], [[e(show_id(names[n]))] + [e(t.columns[c][n]) for c in cols] for n in g.rows[:SHOWN]])
    return fold(e(g.text, 400), "", body + more)


def section(d, n):
    r = d.result
    out = [f"<section class='cd' id='f{n}'><h2>{e(r.new.name)} {pill(d.verdict)}</h2><p class='sum'>Compared with {e(r.old.name)}. Rows are matched on {' and '.join(e(r.title(k)) for k in r.key)} ({e(r.key_note)}).</p>"]
    if d.reasons:
        out.append("<ul class='why'>" + "".join(f"<li class='{PILL[lv]}'>{e(text, 500)}</li>" for _, lv, text, _ in d.reasons) + "</ul>")
    else:
        out.append("<p class='good'>Nothing looks out of the ordinary.</p>")
    tile = lambda label, value: f"<div class='tile'><b>{value:,}</b><span>{label}</span></div>"
    out.append("<div class='tiles'>" + tile("rows today", r.new.rows) + tile("rows last time", r.old.rows) + tile("added", len(r.added)) + tile("removed", len(r.removed)) + tile("changed", r.changed_rows) + "</div>")
    out.append("<h3>What changed</h3>" + ("".join(group_block(r, g) for g in d.groups) or "<p class='line'>Nothing.</p>"))
    if r.new_columns or r.lost_columns:
        for words, cols in (("New column", r.new_columns), ("Column no longer there", r.lost_columns)):
            out += [f"<p class='line'>{words}: {e(r.title(c))}.</p>" for c in cols]
    if r.repeated:
        out.append(fold("IDs that appear more than once, where nobody can say which row changed", len(r.repeated), table(["ID", "Rows last time", "Rows today"], [
            (e(show_id(i)), len(a), len(b)) for i, a, b in r.repeated[:SHOWN]], (1, 2))))
    if r.renames or r.new_ids:
        out.append("<h3>Suggestions, not assumed</h3>")
        out += [f"<p class='line'>{e(r.title(a))} may have been renamed {e(r.title(b))}: {e(why)}. To treat them as one column, add <code>--renamed \"{e(r.title(a))}={e(r.title(b))}\"</code></p>" for a, b, why in r.renames]
        if r.new_ids:
            out.append(fold("Rows that may be the same thing under a new ID", len(r.new_ids), table(["Last file", "Today", "Why"], [
                (e(show_id(r.ids_old[a])), e(show_id(r.ids_new[b])), e(why)) for a, b, why in r.new_ids[:SHOWN]])))
    worst = {name: max(lv for c, lv, *_ in d.reasons if c == name) for name, *_ in d.reasons}
    limit = lambda name, k: "off" if d.limits[name][k] is None else f"{d.limits[name][k]:g} days" if name == "old_date" else "any" if d.limits[name][k] == 0 else f"{d.limits[name][k]:.0%}"
    out.append(fold("The checks", len(CHECKS), "<div class='all'>" + table(["Check", "Result", "Look first past", "Don't use past"], [
        (e(words), pill(worst[name]) if name in worst else "Fine", limit(name, "look"), limit(name, "stop")) for name, words in CHECKS.items()])
        + "</div><p class='sum'>Limits are measured from what's usual for this list. They're in the settings file. \"Same as last time\" works the other way round: it's how rarely past files were unchanged.</p>"))
    if d.notes:
        out.append(fold("Notes", len(d.notes), "<ul class='notes'>" + "".join(f"<li>{e(x, 500)}</li>" for x in d.notes) + "</ul>"))
    return "".join(out) + "</section>"


def write_page(done, path):
    top = "".join(f"<a class='cd pick' href='#f{n}'><span class='d'>{d.day:%a} {d.day.day} {d.day:%b}</span><b>{e(d.name, 40)}</b>{pill(d.verdict)}"
                  f"<span class='s'>{e(first(d), 160)}</span></a>" for n, d in enumerate(done))
    body = (f"<nav class='picks'>{top}</nav>" if len(done) > 1 else "") + "".join(section(d, n) for n, d in enumerate(done))
    css = "\n".join((PAGE / "kit" / f).read_text(encoding="utf-8") for f in ("brand.css", "dashboard.css", "glass-motion.css"))
    parts = {"/*KIT_CSS*/": css, "/*KIT_JS*/": (PAGE / "kit" / "motion.js").read_text(encoding="utf-8"), "<!--BODY-->": body}
    page = re.sub("|".join(map(re.escape, parts)), lambda m: parts[m[0]], (PAGE / "template.html").read_text(encoding="utf-8"))
    Path(path).write_text(page, encoding="utf-8")


def short(r):
    if r.same:
        return "Nothing changed."
    return f"{many(len(r.added), 'row')} added, {len(r.removed):,} removed, {r.changed_rows:,} changed."


def safe_cell(v):
    """Text that Excel would run as a formula gets an apostrophe in front. Plain numbers such as -5 are left alone."""
    s = str(v)
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") and not re.fullmatch(r"[-+]?[\d,]*\.?\d+%?", s.strip()) or s[:1] in "\t\r\n" and s else s


def write_csv(done, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["File", "What happened", "ID", "Column", "Last file", "Today", "Change %"])
        for d in done:
            r = d.result
            put = lambda *cells: out.writerow([safe_cell(c) for c in (r.new.name, *cells)])
            for n in r.removed:
                put("Removed", show_id(r.ids_old[n]), "", "", "", "")
            for n in r.added:
                put("Added", show_id(r.ids_new[n]), "", "", "", "")
            for c, (a, b) in r.rolled.items():
                put("Every row changed", "", r.title(c), a, b, "")
            for c, rows in r.changes.items():
                for x in rows:
                    put("Changed", show_id(x.id), r.title(c), x.was, x.now, percent(x).rstrip("%"))
            for i, a, b in r.repeated:
                put("ID appears more than once", show_id(i), "", f"{len(a)} rows", f"{len(b)} rows", "")
