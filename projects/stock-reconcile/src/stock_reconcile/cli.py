"""Command-line interface for stock-reconcile."""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path
from typing import Sequence

from . import __version__
from .matching import DEFAULT_THRESHOLD
from .normalize import parse_number
from .reconcile import reconcile
from .report import render, write_unmatched_csv, write_variance_csv
from .tables import (
    InputError,
    Problem,
    read_aliases,
    read_counts,
    read_movements,
    read_stock,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="stock-reconcile",
        description=(
            "Reconcile a shop's stock sheet with its sales export: "
            "opening + purchases - sales = expected stock, compared with a physical count."
        ),
    )
    p.add_argument("--stock", required=True, metavar="CSV", help="stock sheet: product, opening quantity, optional unit cost")
    p.add_argument("--sales", required=True, metavar="CSV", help="sales export: product, quantity (negative = customer return)")
    p.add_argument("--purchases", metavar="CSV", help="goods received: product, quantity")
    p.add_argument("--count", metavar="CSV", help="physical count: product, counted quantity")
    p.add_argument("--aliases", metavar="CSV", help="explicit mappings: alias, item (names as written elsewhere -> stock sheet name)")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, metavar="0-1",
                   help=f"minimum similarity for an automatic fuzzy match (default {DEFAULT_THRESHOLD})")
    p.add_argument("--tolerance", default="0", metavar="N",
                   help="ignore count differences up to N units (default 0)")
    p.add_argument("--format", choices=("text", "markdown"), default="text", help="report format on stdout")
    p.add_argument("--only-issues", action="store_true", help="list only items that have flags")
    p.add_argument("--out-dir", metavar="DIR",
                   help="also write variance.csv, unmatched.csv and report.md into DIR")
    p.add_argument("--fail-on-issues", action="store_true",
                   help="exit with status 2 if there are shortages, overages, negative stock, unmatched names or input problems")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0 < args.threshold <= 1:
        print("error: --threshold must be above 0 and at most 1", file=sys.stderr)
        return 1
    try:
        tolerance = parse_number(args.tolerance)
    except ValueError:
        print(f"error: --tolerance must be a number, got {args.tolerance!r}", file=sys.stderr)
        return 1
    if tolerance < 0:
        print("error: --tolerance cannot be negative", file=sys.stderr)
        return 1

    problems: list[Problem] = []
    try:
        stock = read_stock(args.stock, problems)
        sales = read_movements(args.sales, problems)
        purchases = read_movements(args.purchases, problems) if args.purchases else None
        counts = read_counts(args.count, problems) if args.count else None
        aliases = read_aliases(args.aliases, problems) if args.aliases else None
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not stock:
        print(f"error: {Path(args.stock).name} has no usable stock rows", file=sys.stderr)
        return 1

    rec = reconcile(
        stock,
        sales,
        purchases,
        counts,
        aliases,
        problems=problems,
        threshold=args.threshold,
        tolerance=Decimal(tolerance),
        stock_file=Path(args.stock).name,
    )

    sys.stdout.write(render(rec, markdown=args.format == "markdown", only_issues=args.only_issues))

    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        write_variance_csv(rec, out / "variance.csv")
        write_unmatched_csv(rec, out / "unmatched.csv")
        (out / "report.md").write_text(
            render(rec, markdown=True, only_issues=args.only_issues), encoding="utf-8"
        )
        print(f"Wrote variance.csv, unmatched.csv and report.md to {out}", file=sys.stderr)

    return 2 if args.fail_on_issues and rec.has_issues else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
