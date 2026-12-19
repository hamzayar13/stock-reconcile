"""The stock ledger: opening + purchases - sales = expected, compared with a count."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Mapping, Sequence

from .matching import DEFAULT_THRESHOLD, Candidate, Matcher
from .normalize import normalize_name
from .tables import Problem, QtyRow, StockRow

ZERO = Decimal(0)

# Flag names, in the order they are displayed.
SHORT = "SHORT"
OVER = "OVER"
NEGATIVE = "NEGATIVE"
NOT_COUNTED = "NOT COUNTED"
NO_MOVEMENT = "NO MOVEMENT"

SOURCES = ("purchases", "sales", "count")


@dataclass
class ItemLine:
    item: str
    opening: Decimal
    unit_cost: Decimal | None
    purchased: Decimal = ZERO
    sold: Decimal = ZERO
    counted: Decimal | None = None
    flags: list[str] = field(default_factory=list)

    @property
    def expected(self) -> Decimal:
        return self.opening + self.purchased - self.sold

    @property
    def variance(self) -> Decimal | None:
        """Counted minus expected: negative means stock is missing."""
        return None if self.counted is None else self.counted - self.expected

    @property
    def variance_value(self) -> Decimal | None:
        if self.variance is None or self.unit_cost is None:
            return None
        return self.variance * self.unit_cost


@dataclass
class UnmatchedName:
    source: str
    name: str
    ambiguous: bool
    rows: int
    qty: Decimal
    candidates: tuple[Candidate, ...]


@dataclass
class FuzzyMatch:
    source: str
    name: str
    item: str
    score: float
    rows: int
    qty: Decimal


@dataclass
class SourceStats:
    rows: int = 0
    alias: int = 0
    exact: int = 0
    fuzzy: int = 0
    unmatched: int = 0
    ambiguous: int = 0


@dataclass
class Reconciliation:
    lines: list[ItemLine]
    unmatched: list[UnmatchedName]
    fuzzy: list[FuzzyMatch]
    problems: list[Problem]
    stats: dict[str, SourceStats]
    has_purchases: bool
    has_count: bool

    @property
    def has_costs(self) -> bool:
        return any(line.unit_cost is not None for line in self.lines)

    def flagged(self) -> list[ItemLine]:
        return [line for line in self.lines if line.flags]

    def lines_with(self, flag: str) -> list[ItemLine]:
        return [line for line in self.lines if flag in line.flags]

    def total_value(self, flag: str) -> Decimal:
        """Sum of variance values for SHORT or OVER lines that have a unit cost."""
        return sum(
            (line.variance_value for line in self.lines_with(flag) if line.variance_value is not None),
            ZERO,
        )

    @property
    def uncosted(self) -> int:
        """SHORT/OVER lines whose value could not be computed (no unit cost)."""
        return sum(
            1
            for line in self.lines
            if (SHORT in line.flags or OVER in line.flags) and line.unit_cost is None
        )

    @property
    def has_issues(self) -> bool:
        return bool(
            self.unmatched
            or self.problems
            or any(f in line.flags for line in self.lines for f in (SHORT, OVER, NEGATIVE))
        )


def reconcile(
    stock: Sequence[StockRow],
    sales: Iterable[QtyRow],
    purchases: Iterable[QtyRow] | None = None,
    counts: Iterable[QtyRow] | None = None,
    aliases: Mapping[str, str] | None = None,
    *,
    problems: list[Problem] | None = None,
    threshold: float = DEFAULT_THRESHOLD,
    tolerance: Decimal = ZERO,
    stock_file: str = "stock",
) -> Reconciliation:
    """Reconcile a stock sheet against sales, purchases and a physical count.

    Names in sales/purchases/count are matched to stock items with
    :class:`~stock_reconcile.matching.Matcher`; quantities for names that could
    not be matched are *not* applied to any item and are reported instead.
    """
    problems = [] if problems is None else problems

    # 1. Merge stock rows that normalise to the same product.
    lines: dict[tuple, ItemLine] = {}
    for row in stock:
        identity = normalize_name(row.item).identity
        existing = lines.get(identity)
        if existing is None:
            lines[identity] = ItemLine(row.item, row.opening, row.unit_cost)
        else:
            problems.append(
                Problem(stock_file, row.line, f"{row.item!r} duplicates {existing.item!r}; opening quantities added together")
            )
            existing.opening += row.opening
            if existing.unit_cost is None:
                existing.unit_cost = row.unit_cost
    by_name = {line.item: line for line in lines.values()}

    matcher = Matcher(by_name, aliases, threshold=threshold)
    problems.extend(Problem("aliases", None, msg) for msg in matcher.alias_problems)
    problems.extend(
        Problem(stock_file, None, f"{a!r} and {b!r} look like the same product; names matching either are reported as ambiguous")
        for a, b in matcher.look_alikes
    )

    stats = {source: SourceStats() for source in SOURCES}
    unmatched: dict[tuple[str, str], UnmatchedName] = {}
    fuzzy: dict[tuple[str, str], FuzzyMatch] = {}

    def apply(source: str, rows: Iterable[QtyRow], add) -> None:
        for row in rows:
            st = stats[source]
            st.rows += 1
            result = matcher.resolve(row.item)
            if result.status == "matched":
                setattr(st, result.method, getattr(st, result.method) + 1)
                add(by_name[result.item], row.qty)
                if result.method == "fuzzy":
                    key = (source, row.item)
                    entry = fuzzy.setdefault(
                        key, FuzzyMatch(source, row.item, result.item, result.score, 0, ZERO)
                    )
                    entry.rows += 1
                    entry.qty += row.qty
            else:
                ambiguous = result.status == "ambiguous"
                if ambiguous:
                    st.ambiguous += 1
                else:
                    st.unmatched += 1
                key = (source, row.item)
                entry = unmatched.setdefault(
                    key, UnmatchedName(source, row.item, ambiguous, 0, ZERO, result.candidates)
                )
                entry.rows += 1
                entry.qty += row.qty

    def add_purchase(line: ItemLine, qty: Decimal) -> None:
        line.purchased += qty

    def add_sale(line: ItemLine, qty: Decimal) -> None:
        line.sold += qty

    def add_count(line: ItemLine, qty: Decimal) -> None:
        line.counted = qty if line.counted is None else line.counted + qty

    if purchases is not None:
        apply("purchases", purchases, add_purchase)
    apply("sales", sales, add_sale)
    if counts is not None:
        apply("count", counts, add_count)

    has_count = counts is not None
    for line in by_name.values():
        if line.expected < 0:
            line.flags.append(NEGATIVE)
        if has_count:
            if line.counted is None:
                line.flags.append(NOT_COUNTED)
            else:
                variance = line.variance
                if variance < -tolerance:
                    line.flags.append(SHORT)
                elif variance > tolerance:
                    line.flags.append(OVER)
        if line.opening > 0 and line.purchased == 0 and line.sold == 0:
            line.flags.append(NO_MOVEMENT)

    return Reconciliation(
        lines=list(by_name.values()),
        unmatched=sorted(unmatched.values(), key=lambda u: (u.source, u.name.casefold())),
        fuzzy=sorted(fuzzy.values(), key=lambda f: (f.score, f.name.casefold())),
        problems=problems,
        stats=stats,
        has_purchases=purchases is not None,
        has_count=has_count,
    )
