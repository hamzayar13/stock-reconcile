# Roadmap: stock-reconcile

Each daily improvement completes one item below, with tests, and ticks it here. Add newly discovered items at the bottom of the list.

## Shipped in 0.1.0

- [x] Ledger: `opening + purchases − sales` vs a physical count, in exact decimals
- [x] Name normalisation with canonical sizes (`1 kg` = `1000g`, `1.5 ltr` = `1500ml`)
- [x] Matching ladder: aliases, exact (any word order or spacing), then guarded fuzzy; size conflicts never match
- [x] Ambiguous and unmatched names reported with candidates and the quantity left out
- [x] Forgiving CSV readers (BOM, `;`/tab, cp1252, `1,200`, total rows) with line-numbered problems
- [x] Text and Markdown reports; `variance.csv` / `unmatched.csv` outputs; `--fail-on-issues` exit status
- [x] 128 tests on Python 3.11, 3.12, 3.13

## Next

- [ ] **Date filtering**: accept an optional `date` column (ISO and `dd/mm/yyyy`) in sales/purchases and add `--from` / `--to`; report how many rows were excluded
- [ ] **Likely-cause hints**: when a variance equals one purchase or sales row (e.g. `+48` against a 48-unit delivery), say so ("a delivery may not have been recorded")
- [ ] **Synonym file** (`--synonyms`): English/Roman-Urdu equivalents applied before matching (`chai` = `tea`, `chawal` = `rice`, `cheeni` = `sugar`, `dal` = `lentils`), with a small starter list shipped in `examples/`
- [ ] **Accept helper**: `stock-reconcile accept unmatched.csv --aliases aliases.csv` merges reviewed rows into the aliases file, de-duplicating and validating that each target exists in the stock sheet
- [ ] **Self-contained HTML report** (`--format html`): sortable, printable, no external assets
- [ ] **Per-item tolerance**: optional `tolerance` column in the stock sheet for loose goods sold by weight, overriding `--tolerance`
- [ ] **Pack-size conversion**: `dozen`, `box of 12`, `x6`, and an optional `pack_size` column so cartons and pieces reconcile
- [ ] **Reorder flags**: optional `reorder_level` column adds a `LOW` flag on expected stock; with dates, days-of-cover from average daily sales
- [ ] **Excel input/output**: optional `openpyxl` extra to read `.xlsx` directly and write a highlighted variance workbook
- [ ] **JSON output** (`--format json`) for use in other scripts
- [ ] **Decimal-comma option** (`--decimal-comma`) to resolve ambiguous `1,250` as 1.25 for locales that need it
- [ ] **Multiple count files** (shop and godown) summed per item, with per-location columns in the report
- [ ] **Performance**: index tokens so matching 100k sales rows against 5k items stays under a few seconds; add a benchmark test
- [ ] **CI**: GitHub Actions workflow running the tests on Python 3.11–3.13
- [ ] **Property-based tests** (`hypothesis`): normalisation is idempotent, and two names with different canonical sizes never match
