# stock-reconcile

> Find out what stock is really missing: reconcile a small shop's stock sheet with its POS sales export, even when the two spell every product differently.

## The problem

A small retailer (a kiryana or general store, a stationery or mobile-accessory shop) usually keeps stock in an Excel sheet and sells through a cheap POS that can export a CSV. At month end the owner wants one answer: *opening stock + what I bought − what I sold = what should be on the shelf. Does the shelf agree?*

Doing that by hand fails in a boring, expensive way: **the names never match.** The sheet says `Sugar 1kg`; the POS says `SUGAR 1000g`, `Sugar 1 KG` and `Sugar 1kilo`. `Dish Wash Bar` becomes `Dishwash Bar`, `Red Chilli` becomes `Red Chili`, and a cashier types `Bath Soap` without saying whether it was the 100 g or the 150 g one. A plain `VLOOKUP` silently drops every row it cannot match, so sales vanish, shortages look like overages, and real losses hide in the noise. ERP systems (ERPNext, Odoo) solve this by replacing your whole workflow; this tool works with the files you already have.

## What it does

- Computes **expected stock** (`opening + purchases − sales`) per product and compares it with a **physical count**, giving variance in units and, if you give unit costs, in money.
- Matches product names across files **safely**: it understands case, spacing, plurals, word order and units (`1 kg` = `1000g`, `1.5 ltr` = `1500ml`), and treats **size as part of identity**, so `Rice 5kg` is never confused with `Rice 10kg`.
- **Never guesses silently.** Unmatched or ambiguous names are listed with their closest candidates and the quantity that was left out; fuzzy matches are listed with a score so you can double-check them; your own `aliases.csv` always wins.
- Flags `SHORT`, `OVER`, `NEGATIVE` (sold more than you ever had, so a purchase is probably missing), `NOT COUNTED` and `NO MOVEMENT`.
- Reads messy real-world CSVs: Excel BOMs, `;`/tab delimiters, Windows-1252, `1,200`-style numbers, `Total` rows, header names that vary. Bad rows are skipped and reported with their line numbers instead of crashing the run.
- Runs entirely on your computer. No account, no network, no dependencies beyond Python's standard library.

## Quick start

Requires Python 3.11 or newer.

```bash
cd projects/stock-reconcile
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

stock-reconcile \
  --stock examples/stock.csv \
  --sales examples/sales.csv \
  --purchases examples/purchases.csv \
  --count examples/count.csv \
  --aliases examples/aliases.csv
```

Without installing, `PYTHONPATH=src python3 -m stock_reconcile ...` takes the same options.

### Input files

All files are CSV with a header row. Column names are matched loosely (case, `_`/`-`/space ignored); the first name listed is the canonical one.

| Option | File | Columns |
|---|---|---|
| `--stock` (required) | your stock sheet | `item`, `opening`, optional `unit_cost` |
| `--sales` (required) | POS sales export, one row per sale | `item`, `qty` (negative = customer return) |
| `--purchases` | goods received | `item`, `qty` |
| `--count` | physical count | `item`, `counted` |
| `--aliases` | your own mappings | `alias`, `item` (name as written elsewhere → name in the stock sheet) |

Other options: `--threshold 0.85` (how similar a fuzzy match must be), `--tolerance N` (ignore count differences up to N units), `--only-issues`, `--format markdown`, `--out-dir DIR` (writes `variance.csv`, `unmatched.csv`, `report.md`) and `--fail-on-issues` (exit status 2 if anything needs attention, for scripts).

## Example

The `examples/` folder holds fake data for a 22-product shop. The POS names are deliberately messy. A first run **without** `--aliases` reports names it could not place, instead of dropping them:

```
NAMES THAT COULD NOT BE MATCHED

  File   Name in file     Why        Qty left out  Closest stock items
  -----  ---------------  ---------  ------------  --------------------------------------------
  sales  Bath Soap        ambiguous             4  Bath Soap 100g (0.90); Bath Soap 150g (0.90)
  sales  Chai Patti 190g  no match              4  -
  sales  Cooking Oil 5L   no match              2  -
  sales  Masoor Dal 1kg   no match              5  Lentils Masoor 1kg (0.50)
```

`--out-dir` writes these to `unmatched.csv` in the same layout as an aliases file. You review each line, copy the ones that are right into `aliases.csv`, and run again (the bundled `examples/aliases.csv` already resolves three of the four; `Cooking Oil 5L` is genuinely not in the stock sheet, so it stays reported). The full report with aliases:

```
Stock reconciliation: 22 items

  purchases: 9 rows (9 exact/alias)
  sales: 42 rows (40 exact/alias, 1 fuzzy, 1 unmatched)
  stock count: 21 rows (21 exact/alias)

SUMMARY

  Short: 5 item(s), value -2,036.00
  Over: 2 item(s), value +4,230.00
  Not counted: 1 item(s)
  Negative expected stock: 1 item(s) (more sold than opening + purchases; a purchase may be missing or a name mismatched)

ITEMS

  Item                    Opening  Bought  Sold  Expected  Counted  Variance      Value  Flags
  ----------------------  -------  ------  ----  --------  -------  --------  ---------  --------------
  Basmati Rice 5kg             20      10     9        21       21         0       0.00
  Cooking Oil 1L               40      24    37        27       24        -3  -1,560.00  SHORT
  Sugar 1kg                    60      40    78        22       23        +1    +150.00  OVER
  Flour 10kg                   15       0    10         5        5         0       0.00
  Tea Leaves 190g              24      12    23        13       13         0       0.00
  Milk Pack 1L                 36      48    75         9        9         0       0.00
  Laundry Powder 1kg           18       0     7        11       11         0       0.00
  Bath Soap 100g               48      24    34        38       38         0       0.00
  Bath Soap 150g               30       0    17        13       13         0       0.00
  Dish Wash Bar 250g           25      12    20        17       17         0       0.00
  Noodles 65g                 120      60   135        45       41        -4    -180.00  SHORT
  Biscuits Family Pack         40       0    25        15       15         0       0.00
  Toothpaste 100g              22       0     8        14       14         0       0.00
  Red Chilli Powder 200g       16       0     4        12       12         0       0.00
  Salt 800g                    30       0     9        21       20        -1     -60.00  SHORT
  Lentils Masoor 1kg           20       0    11         9        9         0       0.00
  Mineral Water 1.5L           48       0    55        -7       41       +48  +4,080.00  NEGATIVE, OVER
  Cola 1.5L                    36      24    28        32       32         0       0.00
  Cola 500ml                   48       0    29        19       17        -2    -200.00  SHORT
  Notebook A4 200 Pages        30       0    13        17       17         0       0.00
  Ball Pen Blue               100       0    75        25        -         -          -  NOT COUNTED
  Shampoo Sachet              200       0   170        30       27        -3     -36.00  SHORT

  Variance = counted - expected. Negative means stock is missing.

FUZZY MATCHES TO DOUBLE-CHECK

  File   Name in file           Matched to              Score  Rows
  -----  ---------------------  ----------------------  -----  ----
  sales  Red Chili Powder 200g  Red Chilli Powder 200g   0.97     1

  If one is wrong, add the correct pair to your aliases file; aliases always win.

NAMES THAT COULD NOT BE MATCHED

  File   Name in file    Why       Qty left out  Closest stock items
  -----  --------------  --------  ------------  -------------------
  sales  Cooking Oil 5L  no match             2  -

  These quantities were NOT applied to any item. Add a mapping to your aliases file
  (--out-dir writes unmatched.csv to start from), or add the product to the stock
  sheet if it is missing there, and run again.

PROBLEMS IN THE INPUT FILES

  sales.csv:44: skipped a total row
```

Reading it: the `Mineral Water 1.5L` row shows 55 sold against 48 in stock (expected −7) yet 41 on the shelf, which points to a delivery that was never entered (+48), not to a surplus. Cooking oil, noodles, salt, cola and shampoo are short and worth a look. (All numbers and names here are made up.)

## How it works

1. **Ledger.** For each stock item: `expected = opening + purchases − sales`, then `variance = counted − expected`. Quantities use exact decimal arithmetic, so fractional weights do not drift.
2. **Normalise names.** Lower-case, strip punctuation, drop filler words, singularise plurals, and pull sizes out as canonical values (`1 kg`, `1000 gm`, `1 kilo` → `1000g`; `1.5 L` → `1500ml`).
3. **Match in order of trust.** (a) your aliases file; (b) an exact match after normalisation, ignoring word order and spacing (`Soap Bath` = `Bath Soap`, `Tooth Paste` = `Toothpaste`); (c) a fuzzy match, accepted only if it scores at least `--threshold` *and* beats the runner-up by a margin.
4. **Sizes are identity.** If both names state a size and the sizes differ, the score is 0 whatever the words say. Tokens containing digits (`A4`, `200`) must match exactly, so a 200-page and a 2000-page notebook stay apart. A name with no size (`Bath Soap`) matches a single sized item at a small penalty and is reported as *ambiguous* when several sizes exist.
5. **Report, don't guess.** Anything not matched is listed with the quantity that was left out of the totals.

## Tests

```bash
cd projects/stock-reconcile
pip install -e ".[dev]"
pytest
```

128 tests, run on Python 3.11, 3.12 and 3.13. The example data used in this README is also pinned by tests, so the documented numbers cannot drift.

## Roadmap

See [`ROADMAP.md`](ROADMAP.md). Each daily improvement completes one item.

## Limitations

- CSV only for now (export your Excel sheet as CSV). There is no date filtering yet: it reconciles whatever rows you give it, so pass one period's files.
- Matching is a conservative heuristic, not magic. It does not know that `chai` means `tea` or `dal` means `lentils` (use `aliases.csv`; synonym lists are on the roadmap), and a product whose name changed completely needs an alias.
- Units understood: g, kg, mg, ml, l and pieces. Other pack notations (`dozen`, `box of 12`, `x6`) are not converted.
- A variance says *that* units are missing, not *why*: miscounts, unrecorded deliveries, breakage, wrong item rung up and theft look identical. Treat it as a prompt to investigate, never as proof against a person.
- It is an organising aid, not an accounting, tax or audit tool. Monetary values are simply `variance × unit_cost` in whatever currency you use.
