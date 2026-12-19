"""Forgiving CSV readers for the files a small shop actually has.

Real exports are untidy: BOMs from Excel, semicolon or tab delimiters, header
names that differ per POS, "Total" rows at the bottom, quantities like "1,200".
Rows that cannot be used are skipped and reported as problems rather than
crashing the whole run, so one bad line never hides the other 500.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from .normalize import parse_number


class InputError(Exception):
    """A file is missing or lacks a column we cannot do without."""


@dataclass(frozen=True)
class Problem:
    file: str
    line: int | None
    message: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"{where}: {self.message}"


class StockRow(NamedTuple):
    line: int
    item: str
    opening: Decimal
    unit_cost: Decimal | None


class QtyRow(NamedTuple):
    line: int
    item: str
    qty: Decimal


# Header spellings accepted for each column role (compared case-insensitively,
# with "_" and "-" treated as spaces).
_ITEM = ("item", "items", "name", "item name", "product", "product name",
         "description", "particulars", "article", "goods")
_QTY = ("qty", "quantity", "qty sold", "quantity sold", "sold", "units",
        "units sold", "pcs", "qty purchased", "quantity purchased", "purchased",
        "received", "qty received")
_OPENING = ("opening", "opening qty", "opening quantity", "opening stock",
            "opening balance", "open", "on hand", "in stock", "stock", "qty",
            "quantity")
_COUNTED = ("counted", "counted qty", "count", "physical", "physical count",
            "physical stock", "closing", "closing stock", "actual",
            "actual qty", "qty", "quantity", "stock")
_COST = ("unit cost", "cost", "cost price", "purchase price", "buy price", "cp")
_ALIAS = ("alias", "pos name", "name in pos", "other name", "alt name",
          "alternate name", "name in file")
_TARGET = ("item", "stock item", "maps to", "canonical", "official name",
           "stock name", "name in stock sheet")

_TOTAL_LABELS = frozenset({"total", "totals", "grand total", "sub total", "subtotal"})


def _header_key(header: str) -> str:
    return re.sub(r"[\s_\-]+", " ", header.strip().casefold())


def _read_text(path: Path) -> str:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise InputError(f"file not found: {path}") from None
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}") from None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _delimiter(text: str) -> str:
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    counts = {d: first.count(d) for d in (",", ";", "\t", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def _load(path: Path) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Return (headers, [(line_number, {header: cell})]) with blank rows dropped."""
    text = _read_text(path)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    headers: list[str] | None = None
    rows: list[tuple[int, dict[str, str]]] = []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        if headers is None:
            headers = [c.strip() for c in cells]
            continue
        record = {h: (cells[i].strip() if i < len(cells) else "") for i, h in enumerate(headers)}
        rows.append((reader.line_num, record))
    if headers is None:
        raise InputError(f"{path.name} is empty")
    return headers, rows


def _find(headers: list[str], synonyms: tuple[str, ...], taken: set[str]) -> str | None:
    for header in headers:
        if header not in taken and _header_key(header) in synonyms:
            return header
    return None


def _require(headers, synonyms, taken, path, what) -> str:
    column = _find(headers, synonyms, taken)
    if column is None:
        raise InputError(
            f"{path.name}: cannot find a {what} column "
            f"(accepted headers include: {', '.join(synonyms[:4])}). "
            f"Found: {', '.join(headers) or 'none'}"
        )
    taken.add(column)
    return column


def _is_total(item: str) -> bool:
    return _header_key(item) in _TOTAL_LABELS


def _qty_rows(path: Path, problems: list[Problem], qty_synonyms) -> list[QtyRow]:
    headers, rows = _load(path)
    taken: set[str] = set()
    item_col = _require(headers, _ITEM, taken, path, "product name")
    qty_col = _require(headers, qty_synonyms, taken, path, "quantity")
    out: list[QtyRow] = []
    for line, record in rows:
        item, raw_qty = record[item_col], record[qty_col]
        if not item and not raw_qty:
            continue
        if _is_total(item):
            problems.append(Problem(path.name, line, "skipped a total row"))
            continue
        if not item:
            problems.append(Problem(path.name, line, f"quantity {raw_qty!r} has no product name; row skipped"))
            continue
        try:
            qty = parse_number(raw_qty)
        except ValueError:
            problems.append(Problem(path.name, line, f"bad quantity {raw_qty!r} for {item!r}; row skipped"))
            continue
        out.append(QtyRow(line, item, qty))
    return out


def read_movements(path: str | Path, problems: list[Problem]) -> list[QtyRow]:
    """Read a sales or purchases file: one row per sale/receipt."""
    return _qty_rows(Path(path), problems, _QTY)


def read_counts(path: str | Path, problems: list[Problem]) -> list[QtyRow]:
    """Read a physical stock count file."""
    return _qty_rows(Path(path), problems, _COUNTED)


def read_stock(path: str | Path, problems: list[Problem]) -> list[StockRow]:
    """Read the stock sheet: product, opening quantity and (optionally) unit cost."""
    path = Path(path)
    headers, rows = _load(path)
    taken: set[str] = set()
    item_col = _require(headers, _ITEM, taken, path, "product name")
    opening_col = _require(headers, _OPENING, taken, path, "opening quantity")
    cost_col = _find(headers, _COST, taken)
    out: list[StockRow] = []
    for line, record in rows:
        item, raw_open = record[item_col], record[opening_col]
        if not item and not raw_open:
            continue
        if _is_total(item):
            problems.append(Problem(path.name, line, "skipped a total row"))
            continue
        if not item:
            problems.append(Problem(path.name, line, "row has a quantity but no product name; row skipped"))
            continue
        try:
            opening = parse_number(raw_open)
        except ValueError:
            problems.append(Problem(path.name, line, f"bad opening quantity {raw_open!r} for {item!r}; row skipped"))
            continue
        unit_cost = None
        raw_cost = record[cost_col] if cost_col else ""
        if raw_cost:
            try:
                unit_cost = parse_number(raw_cost)
            except ValueError:
                problems.append(Problem(path.name, line, f"bad unit cost {raw_cost!r} for {item!r}; cost ignored"))
        out.append(StockRow(line, item, opening, unit_cost))
    return out


def read_aliases(path: str | Path, problems: list[Problem]) -> dict[str, str]:
    """Read explicit "name in POS -> name in stock sheet" mappings."""
    path = Path(path)
    headers, rows = _load(path)
    taken: set[str] = set()
    alias_col = _require(headers, _ALIAS, taken, path, "alias (name as written elsewhere)")
    target_col = _require(headers, _TARGET, taken, path, "stock item")
    aliases: dict[str, str] = {}
    for line, record in rows:
        alias, target = record[alias_col], record[target_col]
        if not alias and not target:
            continue
        if not alias or not target:
            problems.append(Problem(path.name, line, "alias row needs both columns filled in; row skipped"))
            continue
        aliases[alias] = target
    return aliases
