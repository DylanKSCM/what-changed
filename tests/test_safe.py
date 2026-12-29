import contextlib
import csv
import io
import json
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from helpers import ROOT, items, put, run, safe, settings
import run as command
from whatchanged import report
from whatchanged.read import Stop

MONDAY = date(2026, 3, 2)


class Base(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.dir = Path(self.box.name)

    def judge(self, before, today, day=MONDAY, accept=False, **changes):
        changes.setdefault("key", ["SKU"])
        a, b = put(self.dir, "before.csv", before), put(self.dir, "today.csv", today)
        return run(a, b, settings(**changes), self.dir / "history", "t", day, accept)

    def flags(self, *args, **more):
        return {(name, level) for name, level, _, _ in self.judge(*args, **more).reasons}

    def past(self, texts, first=MONDAY - timedelta(28)):
        """Feed it one file a day."""
        for n, (a, b) in enumerate(zip(texts, texts[1:])):
            self.judge(a, b, first + timedelta(n))


class Limits(Base):
    """Both sides of each cut-off, judged against the last file (100 rows)."""

    def test_rows(self):
        for n, wanted in ((90, None), (89, ("fewer_rows", 1)), (70, ("fewer_rows", 1)), (69, ("fewer_rows", 2)), (125, None), (126, ("more_rows", 1)), (190, ("more_rows", 1)), (191, ("more_rows", 2))):
            got = {f for f in self.flags(items(100), items(n)) if "rows" in f[0] and f[0] != "many_changed"}
            self.assertEqual(got, {wanted} if wanted else set(), n)

    def test_blank(self):
        for n, wanted in ((5, set()), (6, {("went_blank", 1)}), (50, {("went_blank", 1)}), (51, {("went_blank", 2)})):
            today = "".join(re.sub(r",(North|South),", ",,", x) if 0 < i <= n else x for i, x in enumerate(items(100).splitlines(True)))
            self.assertEqual(self.flags(items(100), today), wanted, n)

    def test_changed_type(self):
        for n, wanted in ((2, set()), (3, {("type_changed", 1)}), (50, {("type_changed", 1)}), (51, {("type_changed", 2)})):
            today = "".join(x.rsplit(",", 1)[0] + ",#REF!\n" if 0 < i <= n else x for i, x in enumerate(items(100).splitlines(True)))
            self.assertEqual(self.flags(items(100), today, checks={"totals_moved": {"look": None, "stop": None}}), wanted, n)

    def test_new_values(self):
        for n, wanted in ((10, set()), (11, {("new_values", 1)}), (50, {("new_values", 1)}), (51, {("new_values", 2)})):
            today = "".join(re.sub(r",(North|South),", ",N1,", x) if 0 < i <= n else x for i, x in enumerate(items(100).splitlines(True)))
            self.assertEqual({f for f in self.flags(items(100), today) if f[0] == "new_values"}, wanted, n)

    def test_ids_replaced(self):
        for n, wanted in ((15, set()), (16, {("ids_gone", 1)}), (51, {("ids_gone", 2)})):
            today = items(100).splitlines(True)
            today = today[:20] + [x.replace("A-", "B-") if i < n else x for i, x in enumerate(today[20:])]
            self.assertEqual(self.flags(items(100), "".join(today)), wanted, n)

    def test_totals(self):
        flat = items(100, lambda i: 10)
        for extra, wanted in ((200, set()), (201, {("totals_moved", 1)}), (600, {("totals_moved", 1)}), (601, {("totals_moved", 2)})):
            self.assertEqual(self.flags(flat, items(100, lambda i: 10 + (extra if i == 3 else 0))), wanted, extra)

    def test_repeated_ids(self):
        for n, wanted in ((0, set()), (1, {("repeated_ids", 1)}), (20, {("repeated_ids", 1)}), (25, {("repeated_ids", 1)}), (26, {("repeated_ids", 2)})):
            today = items(100) + "".join(items(n).splitlines(True)[1:])
            self.assertEqual({f for f in self.flags(items(100), today) if f[0] == "repeated_ids"}, wanted, n)

    def test_old_date(self):
        def dated(d):
            return "SKU,As Of,Price\n" + "".join(f"A{i},{d},{i + 5}\n" for i in range(20))
        for days, wanted in ((2, set()), (3, {("old_date", 1)}), (7, {("old_date", 1)}), (8, {("old_date", 2)})):
            got = self.flags(dated(MONDAY - timedelta(30)), dated(MONDAY - timedelta(days)).replace("A3,", "B3,"), date_column="As Of")
            self.assertEqual({f for f in got if f[0] == "old_date"}, wanted, days)

    def test_missing_column(self):
        today = "".join(x.rsplit(",", 1)[0] + "\n" for x in items(100).splitlines())
        self.assertIn(("missing_column", 2), self.flags(items(100), today))

    def test_mass_change(self):
        for n, wanted in ((25, set()), (26, {("many_changed", 1)})):
            today = items(100, lambda i: (10 + i % 7) * (1.1 if i < n else 1))
            self.assertEqual(self.flags(items(100), today), wanted, n)


class CutOff(Base):
    def test_cut_anywhere_is_never_waved_through(self):
        whole = items(200)
        for share in (0.3, 0.55, 0.8, 0.95):
            at = int(len(whole) * share)
            for end in range(at, at + 28):
                d = self.judge(whole, whole[:end])
                self.assertGreater(d.verdict, 0, repr(whole[:end][-20:]))

    def test_last_line_broken(self):
        self.assertIn(("cut_off", 2), self.flags(items(100), items(100)[:-9]))

    def test_cut_inside_quotes_or_a_letter(self):
        whole = items(50).replace("Thing 49", '"Thing, 49"')
        self.assertIn(("cut_off", 2), self.flags(whole, whole[:whole.index("49\"")]))
        accents = items(50).replace("Thing 49", "Café").encode()
        self.assertIn(("cut_off", 2), self.flags(accents, accents[:accents.index("é".encode()) + 1]))

    def test_the_last_rows_gone_is_a_hint_but_a_closed_group_isnt(self):
        self.assertIn(("cut_off", 1), self.flags(items(100), items(95)))
        by_group = "SKU,Group,Price\n" + "".join(f"A{i},{'Elm' if i < 95 else 'Oak'},{i + 9}\n" for i in range(100))
        self.assertEqual(self.flags(by_group, "".join(by_group.splitlines(True)[:96])), set())


class History(Base):
    def test_a_weekend_dip_is_learned(self):
        days = [items(60 if (MONDAY - timedelta(29) + timedelta(n)).weekday() > 4 else 100, lambda i, n=n: 10 + (n == i)) for n in range(29)]
        self.past(days)
        saturday = MONDAY + timedelta(5)
        full, dip = items(100, lambda i: 10), items(60, lambda i: 10)
        self.assertEqual(self.judge(full, dip, saturday).verdict, 0)
        self.assertEqual(self.judge(full, dip, MONDAY + timedelta(1)).verdict, 2)

    def test_same_file_again_depends_on_how_often_that_happens(self):
        busy = [items(100, lambda i, n=n: 10 + (n == i)) for n in range(8)]
        self.past(busy)
        self.assertEqual(self.flags(busy[-1], busy[-1]), {("stale", 2)})
        (self.dir / "history" / "t.json").unlink()
        self.assertEqual(self.flags(busy[-1], busy[-1]), {("stale", 1)})           # nothing to learn from yet
        (self.dir / "history" / "t.json").unlink()
        self.past([busy[n // 3] for n in range(12)])                                # two days in three, nothing changes
        self.assertEqual(self.flags(busy[3], busy[3]), set())

    def test_five_quiet_free_mondays_dont_outweigh_the_rest(self):
        """Nothing changes two days in three, but never on a Monday."""
        n, texts, first = 0, [items(50)], MONDAY - timedelta(28)
        for d in range(1, 29):
            n += (first + timedelta(d - 1)).weekday() in (0, 3)
            texts.append(items(50, lambda i, n=n: 10 + (n == i)))
        self.past(texts, first)
        self.assertEqual(self.flags(texts[-1], texts[-1]), set())

    def test_reordered_is_still_the_same_file(self):
        lines = items(50).splitlines(True)
        d = self.judge("".join(lines), "".join(lines[:1] + lines[:0:-1]))
        self.assertEqual([r[0] for r in d.reasons], ["stale"])

    def test_a_planned_change(self):
        plan = settings()["planned"] + [{"column": "Price", "change": "+4%", "on": str(MONDAY)}]
        own = put(self.dir, "own.json", json.dumps({"planned": plan}))
        planned = safe.load_settings(own, ROOT / "settings.json")["planned"]
        up = lambda pct: items(100, lambda i: round((10 + i) * pct + 1e-9, 2))
        self.assertEqual(self.flags(up(1), up(1.04), planned=planned), set())
        self.assertEqual(self.flags(up(1), up(1.05), planned=planned), {("many_changed", 1)})
        self.assertEqual(self.flags(up(1), up(1.04)), {("many_changed", 1)})

    def test_accept_starts_afresh(self):
        self.past([items(100, lambda i, n=n: 10 + (n == i)) for n in range(8)])
        tuesday = MONDAY + timedelta(1)
        self.assertEqual(self.judge(items(100, lambda i: 10), items(50, lambda i: 10), accept=True).verdict, 2)
        self.assertEqual(self.judge(items(50, lambda i: 10), items(50, lambda i: 10 + (i == 3)), tuesday).verdict, 0)

    def test_running_twice_counts_once(self):
        for _ in range(2):
            self.judge(items(20), items(21))
        self.assertEqual(len(json.loads((self.dir / "history" / "t.json").read_text())["runs"]), 1)

    def test_another_lists_history_stops(self):
        self.judge(items(20), items(21))
        other = "SKU,Color,Weight\n" + "".join(f"A{i},Red{i},{i}\n" for i in range(9))
        with self.assertRaisesRegex(Stop, "--name"):
            self.judge(other, other)


class Privacy(Base):
    def test_ignored_columns_and_values_go_nowhere(self):
        before = items(30).replace("Name", "Secret Name").replace("Thing", "Hidden")
        d = self.judge(before, before.replace("Hidden 3,", "Hidden 99,").replace("South", "West"), ignore=["secret name"])
        report.write_page([d], self.dir / "p.html")
        report.write_csv([d], self.dir / "c.csv")
        kept = (self.dir / "history" / "t.json").read_text()
        for text in ((self.dir / "p.html").read_text(encoding="utf-8"), (self.dir / "c.csv").read_text(encoding="utf-8-sig"), kept):
            self.assertNotRegex(text.lower(), "hidden [0-9]|secret name")
        for value in ("South", "West", "North", "A-00", "16.00"):
            self.assertNotIn(value, kept)

    def test_a_total_of_a_few_rows_isnt_kept(self):
        for n, kept in ((4, False), (5, True)):
            d = self.judge(items(n), items(n, lambda i: 77))
            self.assertEqual("total" in d.now["columns"]["price"], kept)

    def test_the_id_cant_be_ignored(self):
        with self.assertRaisesRegex(Stop, "one or the other"):
            self.judge(items(9), items(9), ignore=["sku"])


class Output(Base):
    def test_csv_is_safe_to_open(self):
        for value, wanted in (("=1+1", "'=1+1"), ("+cmd", "'+cmd"), ("@x", "'@x"), ("-2+3", "'-2+3"), (" =1", "' =1"), ("-5", "-5"), ("-1,200.50", "-1,200.50"), ("Mug", "Mug"), ("", "")):
            self.assertEqual(report.safe_cell(value), wanted)
        d = self.judge("SKU,Note\n=A1,x\nB,y\n", "SKU,Note\n=A1,=HYPERLINK(1)\nB,y\n")
        report.write_csv([d], self.dir / "c.csv")
        rows = list(csv.reader((self.dir / "c.csv").open(encoding="utf-8-sig")))
        self.assertEqual(rows[1], ["today.csv", "Changed", "'=A1", "Note", "x", "'=HYPERLINK(1)", ""])

    def test_html_in_the_data_is_shown_as_text(self):
        nasty = "<script>alert(1)</script>"
        d = self.judge(f"SKU,{nasty}\nA1,x\nB1,y\n", f"SKU,{nasty}\nA1,{nasty}/*KIT_JS*/\n<img src=x>,y\n")
        report.write_page([d], self.dir / "p.html")
        text = (self.dir / "p.html").read_text(encoding="utf-8")
        self.assertNotIn(nasty, text)
        self.assertNotIn("<img", text)
        self.assertIn("&lt;script&gt;", text)


class Command(Base):
    def go(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = command.main([*map(str, args), "--out", str(self.dir / "out"), "--history", str(self.dir / "h")])
        return code, out.getvalue()

    def test_exit_codes(self):
        a, same = put(self.dir, "p_2026-03-02.csv", items(100)), put(self.dir, "p_2026-03-03.csv", items(100, lambda i: 10 + i % 7 + (i == 2)))
        fewer, cut = put(self.dir, "p_2026-03-04.csv", items(95)), put(self.dir, "p_2026-03-05.csv", items(100)[:900])
        self.assertEqual([self.go(a, x)[0] for x in (same, fewer, cut)], [0, 1, 2])
        code, said = self.go(a, self.dir / "gone.csv")
        self.assertEqual((code, said), (3, "Stopped: There's no file called gone.csv there.\n"))
        self.assertEqual(self.go(a)[0], 3)
        self.assertEqual(self.go(a, same, "--date", "tomorrow")[0], 3)
        self.assertEqual(self.go(a, same, "--key", "Nope")[0], 3)

    def test_earlier_files_teach_it(self):
        files = [put(self.dir, f"p_{MONDAY + timedelta(n)}.csv", items(100, lambda i, n=n: 10 + (i == n))) for n in range(7)]
        self.assertEqual(self.go(*files)[0], 0)
        self.assertEqual(len(json.loads((self.dir / "h" / "p.json").read_text())["runs"]), 6)

    def test_bad_settings_stop_plainly(self):
        a = put(self.dir, "a.csv", items(9))
        for text, words in (("{", "valid JSON"), ('{"colour": 1}', "doesn't exist"), ('{"checks": {"rows": {}}}', "isn't right"), ('{"checks": {"stale": {"look": -1}}}', "0 or more"),
                            ('{"planned": [{"column": "Price"}]}', "planned change needs"), ('{"key": "SKU"}', "are lists")):
            code, said = self.go(a, a, "--settings", put(self.dir, "s.json", text))
            self.assertEqual(code, 3)
            self.assertIn(words, said)

    def test_demo_tells_the_story_it_should(self):
        self.assertEqual(self.go()[0], 0)
        done = command.try_demo(self.dir / "again", settings())
        self.assertEqual([(d.name, d.day.day, d.verdict) for d in done], [("supplier_prices", 17, 0), ("supplier_prices", 18, 1), ("supplier_prices", 19, 2), ("supplier_prices", 20, 0),
                                                                          ("store_list", 17, 0), ("store_list", 18, 0), ("store_list", 19, 0), ("store_list", 20, 2)])


if __name__ == "__main__":
    unittest.main()
