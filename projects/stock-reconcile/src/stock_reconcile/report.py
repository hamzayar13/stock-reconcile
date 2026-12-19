"""Render a Reconciliation as plain text, Markdown or CSV."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Sequence

from .normalize import format_number
from .reconcile import (
    NEGATIVE,
    NO_MOVEMENT,
    NOT_COUNTED,
    OVER,
    SHORT,
    ItemLine,
    Reconciliation,
    SourceStats,
)

_SOURCE_LABELS = {"purchases": "purchases", "sales": "sales", "count": "stock count"}
_NAME_WIDTH = 34


def _clip(text: str, width: int = _NAME_WIDTH) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def _qty(value) -> str:
    return format_number(value)


def _signed(value) -> str:
    text = format_number(value)
    return text if text.startswith("-") or text == "0" else "+" + text


def _money(value) -> str:
    return format_number(value, 2)


def _signed_money(value) -> str:
    text = _money(value)
    return text if text.startswith("-") or float(value) == 0 else "+" + text


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]], right: set[int], markdown: bool) -> list[str]:
    if markdown:
        out = ["| " + " | ".join(headers) + " |"]
        out.append("|" + "|".join("---:" if i in right else "---" for i in range(len(headers))) + "|")
        for row in rows:
            out.append("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
        return out
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]

    def fmt(cells: Sequence[str]) -> str:
        parts = [c.rjust(widths[i]) if i in right else c.ljust(widths[i]) for i, c in enumerate(cells)]
        return "  " + "  ".join(parts).rstrip()

    out = [fmt(headers), "  " + "  ".join("-" * w for w in widths)]
    out.extend(fmt(r) for r in rows)
    return out


def _heading(text: str, markdown: bool) -> list[str]:
    return ["", f"## {text}", ""] if markdown else ["", text.upper(), ""]


def _source_summary(label: str, st: SourceStats) -> str:
    parts = []
    exact = st.exact + st.alias
    if exact:
        parts.append(f"{exact} exact/alias")
    if st.fuzzy:
        parts.append(f"{st.fuzzy} fuzzy")
    if st.unmatched:
        parts.append(f"{st.unmatched} unmatched")
    if st.ambiguous:
        parts.append(f"{st.ambiguous} ambiguous")
    detail = ", ".join(parts) if parts else "none"
    return f"{label}: {st.rows} rows ({detail})"


def _ledger(rec: Reconciliation, lines: Sequence[ItemLine], markdown: bool) -> list[str]:
    headers = ["Item", "Opening"]
    if rec.has_purchases:
        headers.append("Bought")
    headers += ["Sold", "Expected"]
    if rec.has_count:
        headers += ["Counted", "Variance"]
        if rec.has_costs:
            headers.append("Value")
    headers.append("Flags")
    rows = []
    for line in lines:
        row = [_clip(line.item), _qty(line.opening)]
        if rec.has_purchases:
            row.append(_qty(line.purchased))
        row += [_qty(line.sold), _qty(line.expected)]
        if rec.has_count:
            row.append("-" if line.counted is None else _qty(line.counted))
            row.append("-" if line.variance is None else _signed(line.variance))
            if rec.has_costs:
                row.append("-" if line.variance_value is None else _signed_money(line.variance_value))
        row.append(", ".join(line.flags))
        rows.append(row)
    right = set(range(1, len(headers) - 1))
    return _table(headers, rows, right, markdown)


def render(rec: Reconciliation, *, markdown: bool = False, only_issues: bool = False) -> str:
    """Build the full human-readable report."""
    out: list[str] = []
    title = f"Stock reconciliation: {len(rec.lines)} items"
    out.append(f"# {title}" if markdown else title)
    out.append("")
    for source in ("purchases", "sales", "count"):
        if source == "purchases" and not rec.has_purchases:
            continue
        if source == "count" and not rec.has_count:
            continue
        out.append(("- " if markdown else "  ") + _source_summary(_SOURCE_LABELS[source], rec.stats[source]))

    # Summary of discrepancies
    out += _heading("Summary", markdown)
    if rec.has_count:
        short, over = rec.lines_with(SHORT), rec.lines_with(OVER)
        row = f"Short: {len(short)} item(s)"
        row2 = f"Over: {len(over)} item(s)"
        if rec.has_costs:
            row += f", value {_signed_money(rec.total_value(SHORT))}"
            row2 += f", value {_signed_money(rec.total_value(OVER))}"
        out.append(("- " if markdown else "  ") + row)
        out.append(("- " if markdown else "  ") + row2)
        if rec.has_costs and rec.uncosted:
            out.append(("- " if markdown else "  ") + f"{rec.uncosted} short/over item(s) have no unit cost and are not valued")
        not_counted = rec.lines_with(NOT_COUNTED)
        if not_counted:
            out.append(("- " if markdown else "  ") + f"Not counted: {len(not_counted)} item(s)")
    else:
        out.append(("- " if markdown else "  ") + "No stock count supplied: showing expected closing stock only.")
    negatives = rec.lines_with(NEGATIVE)
    if negatives:
        out.append(
            ("- " if markdown else "  ")
            + f"Negative expected stock: {len(negatives)} item(s) (more sold than opening + purchases; "
            "a purchase may be missing or a name mismatched)"
        )
    dead = rec.lines_with(NO_MOVEMENT)
    if dead:
        out.append(("- " if markdown else "  ") + f"No movement: {len(dead)} item(s) with stock but no sales or purchases")

    # Ledger
    lines = rec.flagged() if only_issues else rec.lines
    out += _heading("Items" + (" needing attention" if only_issues else ""), markdown)
    if lines:
        out += _ledger(rec, lines, markdown)
    else:
        out.append("  Nothing to show.")
    if rec.has_count:
        out.append("")
        out.append("  Variance = counted - expected. Negative means stock is missing.")

    # Fuzzy matches to double-check
    if rec.fuzzy:
        out += _heading("Fuzzy matches to double-check", markdown)
        rows = [
            [_SOURCE_LABELS[f.source], _clip(f.name), _clip(f.item), f"{f.score:.2f}", str(f.rows)]
            for f in rec.fuzzy
        ]
        out += _table(["File", "Name in file", "Matched to", "Score", "Rows"], rows, {3, 4}, markdown)
        out.append("")
        out.append("  If one is wrong, add the correct pair to your aliases file; aliases always win.")

    # Unmatched / ambiguous
    if rec.unmatched:
        out += _heading("Names that could not be matched", markdown)
        rows = []
        for u in rec.unmatched:
            if u.candidates:
                guess = "; ".join(f"{_clip(c.item, 28)} ({c.score:.2f})" for c in u.candidates)
            else:
                guess = "-"
            rows.append([
                _SOURCE_LABELS[u.source],
                _clip(u.name),
                "ambiguous" if u.ambiguous else "no match",
                _qty(u.qty),
                guess,
            ])
        out += _table(["File", "Name in file", "Why", "Qty left out", "Closest stock items"], rows, {3}, markdown)
        out.append("")
        out.append("  These quantities were NOT applied to any item. Add a mapping to your aliases file")
        out.append("  (--out-dir writes unmatched.csv to start from), or add the product to the stock")
        out.append("  sheet if it is missing there, and run again.")

    # Problems
    if rec.problems:
        out += _heading("Problems in the input files", markdown)
        out.extend(("- " if markdown else "  ") + str(p) for p in rec.problems)

    return "\n".join(out) + "\n"


def write_variance_csv(rec: Reconciliation, path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item", "opening", "purchased", "sold", "expected", "counted",
                         "variance", "unit_cost", "variance_value", "flags"])
        for line in rec.lines:
            writer.writerow([
                line.item,
                _plain(line.opening),
                _plain(line.purchased),
                _plain(line.sold),
                _plain(line.expected),
                "" if line.counted is None else _plain(line.counted),
                "" if line.variance is None else _plain(line.variance),
                "" if line.unit_cost is None else _plain(line.unit_cost),
                "" if line.variance_value is None else _plain(line.variance_value),
                "; ".join(line.flags),
            ])


def write_unmatched_csv(rec: Reconciliation, path: str | Path) -> None:
    """Write unmatched names in the same layout as an aliases file.

    The first two columns (alias, item) are what the aliases file needs; ``item``
    is pre-filled with the best suggestion for plain unmatched names and left
    blank when ambiguous. Review every row before copying it into aliases.csv.
    """
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["alias", "item", "file", "why", "rows", "qty_left_out", "score", "candidates"])
        for u in rec.unmatched:
            best = u.candidates[0] if u.candidates and not u.ambiguous else None
            writer.writerow([
                u.name,
                best.item if best else "",
                u.source,
                "ambiguous" if u.ambiguous else "no match",
                u.rows,
                _plain(u.qty),
                f"{best.score:.2f}" if best else "",
                "; ".join(f"{c.item} ({c.score:.2f})" for c in u.candidates),
            ])


def _plain(value) -> str:
    text = format(value.normalize(), "f") if value != 0 else "0"
    return text
