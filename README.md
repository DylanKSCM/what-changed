# What Changed

Compares today's version of a file with the last one, such as a price list, store list or stock file, and says in plain words what was added, removed and changed. It also says whether today's file looks safe to use, before a report or import relies on it.

![The page for the demo: eight mornings, each marked use it, look first or don't use it, with the reason](docs/page.png)

The products, stores and prices are all made up.

## Try it

Needs Python 3.9 or later. CSV files need nothing else. For Excel files, run `pip install openpyxl` first.

```
python run.py
```

It makes up a supplier price list and a store list, checks them over several days, and tells you which page to open. One day every price quietly goes up 4%. One file stops part way. One is yesterday's, sent again.

For your own files:

```
python run.py last_file.csv todays_file.csv
```

Your files are never changed, and nothing leaves your computer.

## How it works

1. **It finds the ID.** That's the column, or pair of columns, that names each row once. If more than one could be it, it stops and asks: `--key "SKU"` or `--key "Customer,Item"`.
2. **It ignores what isn't a change.** Row order, column order, extra spaces, capitals in headings, `1,200.00` or `1200`, `3/2/2026` or `2026-03-02`.
3. **It says a lot in a little.** 300 prices all up 4% is one sentence, not 300 rows. Every change is also in a CSV that's safe to open in Excel.
4. **It suggests, but doesn't assume.** A column or ID that looks renamed is pointed out, and you decide. If an ID appears twice and nobody could say which row changed, it says that.
5. **It gives a verdict.** Use it, look first, or don't use it, always with the reasons.

| The verdict looks for | |
|---|---|
| Rows | Far fewer or more than usual, many IDs gone, the same ID twice, a file cut off part way |
| Columns | Missing, gone blank, holding a different kind of value, or values the last file didn't have |
| Numbers | Totals that moved far more than usual, or many rows changing at once |
| Age | Nothing changed when something normally does, or an old date inside |

"Usual" comes from past files on the same weekday, or at month-end, so a normal weekend dip is fine. With fewer than four past files, it compares with the last one and says so.

**In a scheduled job,** go on only if the exit code is 0. Look first is 1, don't use it is 2, and 3 means it couldn't compare the files.

## How well it does

Tested on made-up files that change daily for about six weeks, then end with a planted problem or something harmless. The limits were set on three kinds of list. The unseen files had five kinds.

| | First unseen run | After one fix, on new unseen files |
|---|---|---|
| Changes found exactly, row for row | 6,303 of 6,303 | 6,308 of 6,308 |
| Problems caught | **99 of 116** | 104 of 116 |
| False alarms on harmless last days | **3 of 52** | 0 of 52 |
| False alarms on ordinary days | **64 of 2,953** | 26 of 2,958 |

**Go by the first column.** That run showed a flaw: lists that often don't change were called old copies. It judged that from only five files, and now uses up to 30.

- **Small problems get through.** In the first run it caught 13 of 25 that touched under 10% of rows, 30 of 35 that touched 10% to 30%, and all 26 larger ones.
- **Missing rows were the weak spot:** 3 of 10 caught, against 6 of 10 in the second run. A steady list that loses 7% of its rows is under the 10% limit. For lists like that, set a lower one.
- **A price change on under a quarter of the rows isn't flagged.** It's listed as a change, but the verdict is still "use it". Only 1 of 6 unplanned price changes was flagged.
- Most false alarms left in the second run are the first busy month-end it ever sees.

**What flatters these numbers:** one program made all the files, and the same author wrote it and the tool. The files are tidy, and the planted problems are kinds the tool was built to look for. Planned price rises were listed in the settings first, as you'd need to do. A resent file wasn't tested on lists that often don't change, because nothing could tell the two apart. The made-up month-end rush falls on the last working day, which is also where the tool expects it. The ID column was given. Asked to find it alone, it was right all 168 times, but the made-up headings are easy.

```
python tests/run_all.py             57 tests, a few seconds
python scoring/score.py --show      the score, with every mistake (about two minutes)
python tests/browser_check.py       optional: opens the page in Chrome (needs Playwright)
```

The saved results are in `docs/`. To repeat the second run, add `--first 2000`. The first run can't be repeated exactly, because the tool has been fixed since.

**Speed:** two files of 200,000 rows and 6 columns took 7 seconds as CSV and 39 as Excel.

## Settings

`settings.json` holds the limits. To change some for one list, put just those in another file and add `--settings my_list.json`.

| Setting | Meaning |
|---|---|
| `key`, `renamed`, `sheet` | The ID columns, columns you know were renamed, which Excel sheet |
| `ignore` | Columns never compared, shown or stored |
| `planned` | Changes you expect: `{"column": "Unit Price", "change": "+4%", "on": "2026-03-18"}` |
| `day_first`, `date_column` | How to read 03/04/2026, and which date should be recent |
| `checks` | For each check, how far from usual means look first, and how far means don't use it |

If a big change is right, such as half the list being retired, run it again with `--accept`. What's usual is then learned afresh from that day.

**What it remembers:** column headings, counts and totals, in `history/`. Never a value from a row. A total of fewer than five values isn't kept, because it could give one away. The page and the CSV do show your data, so treat them like the file itself.

## Limits

- "Use it" means nothing looked unusual. It doesn't mean the file is right.
- "Values the last file didn't have" looks back one file only, because past values aren't kept.
- A problem nobody fixes becomes the usual after a week or two.
- If every date could be read two ways, like 03/04/2026, it reads month first and says so.
- It expects one table per sheet. For messy exports with subtotals and footers, clean them first.
- An Excel formula with no saved answer is read as blank.

---

The page's look comes from the [Single-File Dashboard Kit](https://github.com/DylanKSCM/single-file-dashboard-kit), copied into `whatchanged/page/kit`.

*Built by Dylan Krpan. Everything here is made up.*
