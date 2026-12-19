from decimal import Decimal

import pytest

from stock_reconcile.tables import (
    InputError,
    read_aliases,
    read_counts,
    read_movements,
    read_stock,
)


def test_reads_a_plain_stock_sheet(write):
    path = write("stock.csv", "item,opening,unit_cost\nSugar 1kg,60,150\nSalt 800g,30,\n")
    problems = []
    rows = read_stock(path, problems)
    assert [(r.item, r.opening, r.unit_cost) for r in rows] == [
        ("Sugar 1kg", Decimal(60), Decimal(150)),
        ("Salt 800g", Decimal(30), None),
    ]
    assert problems == []


def test_header_names_are_forgiving(write):
    path = write("stock.csv", "Product Name,Opening Stock,Cost Price\nSugar,5,2\n")
    (row,) = read_stock(path, [])
    assert (row.item, row.opening, row.unit_cost) == ("Sugar", 5, 2)


def test_semicolon_and_tab_delimiters(write):
    semi = write("a.csv", "item;qty\nSugar;5\n")
    tab = write("b.csv", "item\tqty\nSugar\t6\n")
    assert read_movements(semi, [])[0].qty == 5
    assert read_movements(tab, [])[0].qty == 6


def test_excel_bom_is_handled(write):
    path = write("sales.csv", "\ufeffitem,qty\nSugar,5\n")
    assert read_movements(path, [])[0].item == "Sugar"


def test_windows_1252_files_are_read(write):
    path = write("sales.csv", "item,qty\nCaf\u00e9 Latte,5\n", encoding="cp1252")
    assert read_movements(path, [])[0].item == "Caf\u00e9 Latte"


def test_quantities_with_separators(write):
    path = write("sales.csv", 'item,qty\nSugar,"1,200"\nSalt,2.5\nOil,"1,5"\nBag,(2)\n')
    assert [r.qty for r in read_movements(path, [])] == [1200, Decimal("2.5"), Decimal("1.5"), -2]


def test_bad_rows_are_skipped_and_reported_with_line_numbers(write):
    path = write("sales.csv", "item,qty\nSugar,5\nSalt,lots\n,4\nTotal,9\n\nOil,\n")
    problems = []
    rows = read_movements(path, problems)
    assert [r.item for r in rows] == ["Sugar"]
    messages = [str(p) for p in problems]
    assert any(m.startswith("sales.csv:3:") and "lots" in m for m in messages)
    assert any(m.startswith("sales.csv:4:") and "no product name" in m for m in messages)
    assert any(m.startswith("sales.csv:5:") and "total" in m for m in messages)
    assert any(m.startswith("sales.csv:7:") and "Oil" in m for m in messages)


def test_blank_rows_are_ignored_silently(write):
    path = write("sales.csv", "item,qty\n\nSugar,5\n , \n")
    problems = []
    assert len(read_movements(path, problems)) == 1
    assert problems == []


def test_missing_quantity_column_is_a_clear_error(write):
    path = write("sales.csv", "item,colour\nSugar,white\n")
    with pytest.raises(InputError) as err:
        read_movements(path, [])
    assert "quantity" in str(err.value) and "item, colour" in str(err.value)


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(InputError, match="file not found"):
        read_stock(tmp_path / "nope.csv", [])


def test_empty_file_is_a_clear_error(write):
    with pytest.raises(InputError, match="empty"):
        read_stock(write("stock.csv", ""), [])


def test_bad_unit_cost_is_ignored_with_a_warning(write):
    path = write("stock.csv", "item,opening,unit_cost\nSugar,5,cheap\n")
    problems = []
    (row,) = read_stock(path, problems)
    assert row.unit_cost is None
    assert "unit cost" in str(problems[0])


def test_count_file_accepts_qty_or_counted(write):
    a = write("a.csv", "item,counted\nSugar,5\n")
    b = write("b.csv", "item,qty\nSugar,6\n")
    assert read_counts(a, [])[0].qty == 5
    assert read_counts(b, [])[0].qty == 6


def test_aliases(write):
    path = write("aliases.csv", "alias,item\nChai,Tea 190g\n,\nHalf,\n")
    problems = []
    assert read_aliases(path, problems) == {"Chai": "Tea 190g"}
    assert "both columns" in str(problems[0])


def test_unmatched_csv_layout_is_readable_as_aliases(write):
    path = write("u.csv", "alias,item,file,why\nChai,Tea 190g,sales,no match\n")
    assert read_aliases(path, []) == {"Chai": "Tea 190g"}
