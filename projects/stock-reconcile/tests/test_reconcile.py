from decimal import Decimal

import pytest

from stock_reconcile.reconcile import (
    NEGATIVE,
    NO_MOVEMENT,
    NOT_COUNTED,
    OVER,
    SHORT,
    reconcile,
)
from stock_reconcile.tables import QtyRow, StockRow

D = Decimal


def stock(*rows):
    return [StockRow(i + 2, name, D(opening), None if cost is None else D(cost)) for i, (name, opening, cost) in enumerate(rows)]


def qty(*rows):
    return [QtyRow(i + 2, name, D(q)) for i, (name, q) in enumerate(rows)]


def line(rec, item):
    return next(l for l in rec.lines if l.item == item)


def test_expected_is_opening_plus_purchases_minus_sales():
    rec = reconcile(
        stock(("Sugar 1kg", 60, None)),
        qty(("Sugar 1kg", 30), ("sugar 1000g", 8)),
        qty(("SUGAR 1 kg", 40)),
    )
    sugar = line(rec, "Sugar 1kg")
    assert (sugar.opening, sugar.purchased, sugar.sold, sugar.expected) == (60, 40, 38, 62)


def test_customer_returns_are_negative_sales():
    rec = reconcile(stock(("Sugar 1kg", 10, None)), qty(("Sugar 1kg", 5), ("Sugar 1kg", -2)))
    assert line(rec, "Sugar 1kg").sold == 3


def test_variance_is_counted_minus_expected():
    rec = reconcile(
        stock(("Oil 1L", 40, 520), ("Rice 5kg", 10, 1450)),
        qty(("Oil 1L", 16), ("Rice 5kg", 2)),
        None,
        qty(("Oil 1L", 21), ("Rice 5kg", 9)),
    )
    oil, rice = line(rec, "Oil 1L"), line(rec, "Rice 5kg")
    assert (oil.expected, oil.counted, oil.variance) == (24, 21, -3)
    assert oil.variance_value == -1560
    assert (rice.variance, SHORT in rice.flags) == (1, False)
    assert OVER in rice.flags and SHORT in oil.flags
    assert rec.total_value(SHORT) == -1560 and rec.total_value(OVER) == 1450


def test_matching_counted_stock_has_no_flags():
    rec = reconcile(stock(("Salt 800g", 10, None)), qty(("Salt 800g", 4)), None, qty(("Salt 800g", 6)))
    assert line(rec, "Salt 800g").flags == []
    assert not rec.has_issues


def test_tolerance_forgives_small_differences():
    args = (stock(("Salt 800g", 10, None)), qty(("Salt 800g", 4)), None, qty(("Salt 800g", 5)))
    assert SHORT in reconcile(*args).lines[0].flags
    assert reconcile(*args, tolerance=D(1)).lines[0].flags == []
    assert SHORT in reconcile(*args, tolerance=D("0.5")).lines[0].flags


def test_item_missing_from_the_count_is_flagged():
    rec = reconcile(stock(("A", 5, None), ("B", 5, None)), qty(("A", 1), ("B", 1)), None, qty(("A", 4)))
    assert NOT_COUNTED in line(rec, "B").flags
    assert line(rec, "B").variance is None
    assert NOT_COUNTED not in line(rec, "A").flags


def test_no_count_file_means_no_count_flags():
    rec = reconcile(stock(("A", 5, None)), qty(("A", 1)))
    assert rec.has_count is False
    assert line(rec, "A").flags == []


def test_selling_more_than_you_had_is_flagged_negative():
    rec = reconcile(stock(("Water", 48, None)), qty(("Water", 55)))
    assert line(rec, "Water").expected == -7
    assert NEGATIVE in line(rec, "Water").flags
    assert rec.has_issues


def test_dead_stock_is_flagged_only_when_there_is_stock():
    rec = reconcile(stock(("Slow", 5, None), ("Empty", 0, None), ("Moving", 5, None)), qty(("Moving", 1)))
    assert NO_MOVEMENT in line(rec, "Slow").flags
    assert NO_MOVEMENT not in line(rec, "Empty").flags
    assert NO_MOVEMENT not in line(rec, "Moving").flags


def test_unmatched_names_are_reported_and_not_applied():
    rec = reconcile(
        stock(("Tea Leaves 190g", 10, None)),
        qty(("Chai Patti 190g", 4), ("Chai Patti 190g", 3), ("Tea Leaves 190g", 1)),
    )
    assert line(rec, "Tea Leaves 190g").sold == 1
    (u,) = rec.unmatched
    assert (u.source, u.name, u.rows, u.qty, u.ambiguous) == ("sales", "Chai Patti 190g", 2, 7, False)
    assert rec.stats["sales"].unmatched == 2
    assert rec.has_issues


def test_aliases_fix_unmatched_names():
    rec = reconcile(
        stock(("Tea Leaves 190g", 10, None)),
        qty(("Chai Patti 190g", 4)),
        aliases={"Chai Patti 190g": "Tea Leaves 190g"},
    )
    assert line(rec, "Tea Leaves 190g").sold == 4
    assert rec.unmatched == []
    assert rec.stats["sales"].alias == 1


def test_ambiguous_names_list_every_candidate():
    rec = reconcile(stock(("Soap 100g", 5, None), ("Soap 150g", 5, None)), qty(("Soap", 2)))
    (u,) = rec.unmatched
    assert u.ambiguous
    assert {c.item for c in u.candidates} == {"Soap 100g", "Soap 150g"}
    assert all(l.sold == 0 for l in rec.lines)


def test_fuzzy_matches_are_listed_for_review():
    rec = reconcile(stock(("Red Chilli Powder 200g", 5, None)), qty(("Red Chili Powder 200g", 2), ("Red Chili Powder 200g", 1)))
    (f,) = rec.fuzzy
    assert (f.name, f.item, f.rows, f.qty) == ("Red Chili Powder 200g", "Red Chilli Powder 200g", 2, 3)
    assert 0.85 <= f.score < 1


def test_duplicate_stock_rows_are_merged_with_a_warning():
    rec = reconcile(stock(("Sugar 1kg", 10, 150), ("SUGAR 1 KG", 5, None)), [])
    assert len(rec.lines) == 1
    assert rec.lines[0].opening == 15 and rec.lines[0].unit_cost == 150
    assert any("duplicates" in str(p) for p in rec.problems)


def test_look_alike_stock_items_are_reported():
    rec = reconcile(stock(("Tooth Paste 100g", 5, None), ("Toothpaste 100g", 5, None)), [])
    assert any("look like the same product" in str(p) for p in rec.problems)


def test_alias_to_missing_item_is_a_problem():
    rec = reconcile(stock(("A", 1, None)), [], aliases={"x": "Nope"})
    assert any("not in the stock sheet" in str(p) for p in rec.problems)


def test_decimal_quantities_do_not_drift():
    rec = reconcile(stock(("Rice loose kg", "0.3", None)), qty(("Rice loose kg", "0.1")), None, qty(("Rice loose kg", "0.2")))
    assert line(rec, "Rice loose kg").flags == []


def test_repeated_count_rows_are_added_together():
    rec = reconcile(stock(("Sugar 1kg", 10, None)), [], None, qty(("Sugar 1kg", 4), ("Sugar 1kg", 6)))
    assert line(rec, "Sugar 1kg").counted == 10


def test_uncosted_discrepancies_are_counted():
    rec = reconcile(
        stock(("A", 5, 10), ("B", 5, None)), [], None, qty(("A", 4), ("B", 4)),
    )
    assert rec.has_costs and rec.uncosted == 1
    assert rec.total_value(SHORT) == -10


def test_row_stats_per_source():
    rec = reconcile(
        stock(("Sugar 1kg", 10, None)),
        qty(("Sugar 1kg", 1), ("sugar 1 kg", 1), ("Unknown thing", 1)),
        qty(("Sugar 1kg", 2)),
    )
    assert (rec.stats["sales"].rows, rec.stats["sales"].exact, rec.stats["sales"].unmatched) == (3, 2, 1)
    assert rec.stats["purchases"].rows == 1 and rec.has_purchases
