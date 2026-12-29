import tempfile
import unittest
from pathlib import Path

from helpers import HEAD, cells, items, names, put, two
from whatchanged.compare import Ask, find_key
from whatchanged.groups import groups
from whatchanged.read import Stop, read


class Changes(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.dir = self.box.name

    def texts(self, r):
        return [g.text for g in groups(r)]

    def test_worked_by_hand(self):
        r = two(self.dir, HEAD + "A1,Mug,4.50,2026-01-05\nA2,Lamp,20.00,2026-01-05\nA3,Tray,7.00,2026-01-05\n",
                HEAD + "A1,Mug,4.75,2026-01-05\nA3,Tray,7.00,2026-01-06\nA4,Stool,31.00,2026-01-06\n")
        self.assertEqual((names(r, 0), names(r, 1)), (["A2"], ["A4"]))
        self.assertEqual(cells(r), {("A1", "price"): ("4.50", "4.75"), ("A3", "checked"): ("2026-01-05", "2026-01-06")})
        self.assertEqual(r.changed_rows, 2)

    def test_looks_different_but_isnt(self):
        r = two(self.dir, HEAD + "A1,Big  Mug,1200,2026-03-02\nA2,Lamp,-5.5,2026-03-14\n",
                "checked; PRICE ;Name;sku\n14-Mar-2026;(5.50);Lamp;A2\n3/2/2026;\"$1,200.00\"; Big Mug ;A1\n")
        self.assertTrue(r.same, cells(r))

    def test_things_that_are_changes(self):
        for before, today in (("00417", "417"), ("$5", "€5"), ("Open", "open"), ("5", ""), ("20%", "20"), ("1.10", "1.01"), ("2026-03-02", "2026-03-03")):
            r = two(self.dir, f"SKU,V\nA1,{before}\nA2,{before}\n", f"SKU,V\nA1,{today}\nA2,{before}\n")
            self.assertEqual(cells(r), {("A1", "v"): (before, today)}, before)

    def test_text_that_only_looks_like_a_number_is_left_alone(self):
        r = two(self.dir, "SKU,Model\nA1,1E5\nA2,B7\nA3,C9\n", "SKU,Model\nA1,100000\nA2,B7\nA3,C9\n")
        self.assertEqual(len(cells(r)), 1)

    def test_decimal_commas(self):
        r = two(self.dir, "SKU;Price\nA1;1.234,50\nA2;8,25\n", "SKU,Price\nA1,1234.50\nA2,8.25\n")
        self.assertTrue(r.same, cells(r))

    def test_day_first_is_worked_out_or_owned_up_to(self):
        r = two(self.dir, "SKU,D\nA1,2026-04-03\nA2,2026-04-25\n", "SKU,D\nA1,03/04/2026\nA2,25/04/2026\n")
        self.assertTrue(r.same)
        before, today = "SKU,D\nA1,2026-04-03\nA2,2026-04-05\n", "SKU,D\nA1,03/04/2026\nA2,05/04/2026\n"
        r = two(self.dir, before, today)
        self.assertTrue(any("could be day first or month first" in n for n in r.notes))
        self.assertTrue(two(self.dir, before, today, day_first=True).same)

    def test_excel_and_csv_agree(self):
        import openpyxl
        from datetime import datetime
        book = openpyxl.Workbook()
        book.active.append(["SKU", "Name", "Price", "Checked"])
        book.active.append([412, "Mug", 0.1 + 0.2, datetime(2026, 3, 2)])
        book.active["A2"].number_format = "00000"
        book.active.append(["00413", "Lamp", 1200, datetime(2026, 3, 14)])
        path = Path(self.dir) / "t.xlsx"
        book.save(path)
        from whatchanged.compare import compare
        old = read(put(self.dir, "o.csv", HEAD + "00412,Mug,0.30,2026-03-02\n00413,Lamp,\"1,200.00\",2026-03-14\n"))
        self.assertTrue(compare(old, read(path), ["sku"]).same)

    def test_a_column_with_the_same_new_date_on_every_row_is_one_sentence(self):
        r = two(self.dir, "SKU,As Of\nA1,2026-03-02\nA2,2026-03-02\n", "SKU,As Of\nA1,2026-03-03\nA2,2026-03-03\n")
        self.assertEqual((r.changed_rows, self.texts(r)), (0, ["As Of: every row went from 2026-03-02 to 2026-03-03."]))

    # --- the same ID more than once

    def test_repeated_ids_are_paired_only_when_it_is_clear(self):
        head = "SKU,Price\n"
        r = two(self.dir, head + "A1,5\nA1,6\nA2,1\n", head + "A1,6\nA1,7\nA2,1\n")          # 6 matches 6, so 5 became 7
        self.assertEqual((cells(r), r.repeated, r.repeats_today), ({("A1", "price"): ("5", "7")}, [], 1))
        r = two(self.dir, head + "A1,5\nA1,6\nA2,1\n", head + "A1,8\nA1,7\nA2,1\n")          # nobody can say which became which
        self.assertEqual((cells(r), len(r.repeated)), ({}, 1))
        r = two(self.dir, head + "A1,5\nA2,1\n", head + "A1,5\nA1,5\nA2,1\n")
        self.assertEqual((names(r, 1), cells(r)), (["A1"], {}))

    def test_rows_without_an_id(self):
        r = two(self.dir, "SKU,Price\nA1,5\n,9\n", "SKU,Price\nA1,5\n,9\n,10\n")
        self.assertEqual((names(r, 0), names(r, 1)), ([], [""]))
        self.assertTrue(any("2 rows have no ID" in n for n in r.notes))

    # --- choosing the ID

    def key(self, before, today, given=(), kept=()):
        old, new = read(put(self.dir, "b.csv", before)), read(put(self.dir, "t.csv", today))
        return find_key(old, new, list(given), list(kept))[0]

    def test_finds_the_id(self):
        self.assertEqual(self.key(items(30), items(30)), ["sku"])
        two_part = "Customer,Item,Price\n" + "".join(f"C{c},I{i},{c + i}.50\n" for c in range(5) for i in range(5))
        self.assertEqual(self.key(two_part, two_part), ["customer", "item"])

    def test_asks_when_two_columns_could_be_the_id(self):
        text = "Badge,Label\n" + "".join(f"B{i},L{i}\n" for i in range(9))
        with self.assertRaisesRegex(Ask, 'More than one column could be the ID.*--key "Badge", --key "Label"'):
            self.key(text, text)
        self.assertEqual(self.key(text, text, ["label"]), ["label"])

    def test_asks_when_nothing_names_a_row(self):
        text = "Color,Size\nRed,S\nRed,S\nBlue,M\nBlue,M\n"
        with self.assertRaisesRegex(Ask, "No column names each row once"):
            self.key(text, text)

    def test_a_renamed_id_column_is_a_question(self):
        with self.assertRaisesRegex(Ask, '--renamed "SKU=Item Code"'):
            self.key(items(30), items(30).replace("SKU", "Item Code"), kept=["sku"])

    # --- suggestions

    def test_a_renamed_column_is_suggested_not_assumed(self):
        before, today = items(30), items(30).replace("Price", "Unit Cost")
        r = two(self.dir, before, today)
        self.assertEqual((r.lost_columns, r.renames[0][:2]), (["price"], ("price", "unit cost")))
        r = two(self.dir, before, today, renamed={"price": "unit cost"})
        self.assertTrue(r.same)

    def test_an_unrelated_new_column_isnt_suggested(self):
        lines = items(30).splitlines()
        today = "\n".join([lines[0].replace("Price", "Color")] + [x.rsplit(",", 1)[0] + ",Red" for x in lines[1:]]) + "\n"
        self.assertEqual(two(self.dir, items(30), today).renames, [])

    def test_a_new_id_on_a_near_identical_row_is_suggested(self):
        r = two(self.dir, items(30), items(30).replace("A-0007,Thing 7", "B-9999,Thing 7"))
        self.assertEqual((names(r, 0), names(r, 1)), (["A-0007"], ["B-9999"]))
        self.assertEqual([(r.ids_old[a], r.ids_new[b]) for a, b, _ in r.new_ids], [("A-0007", "B-9999")])

    def test_rows_that_all_look_alike_arent_suggested(self):
        before = "SKU,Group,Status\n" + "".join(f"A{i},North,Open\n" for i in range(9))
        self.assertEqual(two(self.dir, before, before.replace("A3,", "B3,")).new_ids, [])

    def test_lost_zeros_are_suggested(self):
        r = two(self.dir, "SKU,V\n00417,a\n00418,b\n", "SKU,V\n417,a\n418,b\n")
        self.assertEqual((len(r.new_ids), len(r.added)), (2, 2))

    # --- many changes, few sentences

    def test_300_prices_up_4_percent_is_one_sentence(self):
        r = two(self.dir, items(300, lambda i: 5 + i * 0.37), items(300, lambda i: round((5 + i * 0.37) * 1.04 + 1e-9, 2)))
        self.assertEqual(self.texts(r), ["Price: all 300 rows went up 4%."])

    def test_five_alike_make_a_sentence_and_four_dont(self):
        for n, wanted in ((5, "Price: 5 rows went up 10%."), (4, "Price: 4 changes, all up.")):
            r = two(self.dir, items(40, lambda i: 10 + i), items(40, lambda i: (10 + i) * (1.1 if i in (1, 2, 4, 7, 11)[:n] else 1)))
            self.assertEqual(self.texts(r), [wanted])

    def test_what_the_rows_share(self):
        lines = items(40).splitlines(True)
        r = two(self.dir, "".join(lines), "".join(x for x in lines if "South" not in x))
        self.assertEqual(self.texts(r), ["10 rows were removed, all of them Group = South. Nothing is left for it today."])

    def test_same_words_same_change(self):
        r = two(self.dir, items(12), items(12).replace("South", "Coast"))
        self.assertIn("3 rows went from South to Coast", self.texts(r)[0])


class BadFiles(unittest.TestCase):
    def stops(self, content, words, name="x.csv", **more):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(Stop, words):
                read(put(d, name, content), **more)

    def test_plain_messages(self):
        self.stops("", "is empty")
        self.stops("SKU,Price\n", "headings but no rows")
        self.stops("1,2\n3,4\n", "doesn't look like column headings")
        self.stops("a", "isn't a CSV", name="x.pdf")
        self.stops(b"PK\x03\x04zz", "won't open as an Excel file", name="x.xlsx")
        self.stops("SKU\nA1\n", "Every column .* ignore list", ignore=["sku"])
        with self.assertRaisesRegex(Stop, "no file called"):
            read("nowhere.csv")

    def test_two_sheets_is_a_question(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as d:
            book = openpyxl.Workbook()
            book.active.title = "May"
            for sheet in (book.active, book.create_sheet("June")):
                sheet.append(["SKU", "Price"])
                sheet.append(["A1", 5])
            path = Path(d) / "x.xlsx"
            book.save(path)
            with self.assertRaisesRegex(Stop, '--sheet "May", --sheet "June"'):
                read(path)
            self.assertEqual(read(path, sheet="june").rows, 1)

    def test_titles_above_the_headings_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            t = read(put(d, "x.csv", "Price list\n\nSKU,Name,Price\nA1,Mug,5\nA2,Lamp,6\n"))
            self.assertEqual((list(t.columns), t.rows), (["sku", "name", "price"], 2))


if __name__ == "__main__":
    unittest.main()
