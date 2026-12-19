import csv
import re

import pytest

from stock_reconcile import __version__
from stock_reconcile.cli import main


def run(capsys, *argv):
    code = main([str(a) for a in argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def shop(write):
    return {
        "stock": write("stock.csv", "item,opening,unit_cost\nSugar 1kg,60,150\nSalt 800g,30,60\n"),
        "sales": write("sales.csv", "item,qty\nSUGAR 1000g,8\nSugar 1 kg,6\nSalt 800g,2\nMystery Item,3\n"),
        "purchases": write("purchases.csv", "item,qty\nSugar 1kg,10\n"),
        "count": write("count.csv", "item,counted\nSugar 1kg,55\nSalt 800g,28\n"),
    }


def test_basic_report(capsys, shop):
    code, out, err = run(capsys, "--stock", shop["stock"], "--sales", shop["sales"])
    assert code == 0 and err == ""
    assert "Stock reconciliation: 2 items" in out
    assert "Sugar 1kg" in out and "46" in out  # 60 - 14
    assert "Mystery Item" in out and "NOT applied" in out
    assert "No stock count supplied" in out


def test_full_report_with_count(capsys, shop):
    code, out, _ = run(
        capsys, "--stock", shop["stock"], "--sales", shop["sales"],
        "--purchases", shop["purchases"], "--count", shop["count"],
    )
    assert code == 0
    # Sugar: 60 opening + 10 bought - 14 sold = 56 expected, 55 counted -> 1 short at 150 each.
    assert "Short: 1 item(s), value -150.00" in out
    assert "Over: 0 item(s), value 0.00" in out


def test_markdown_format(capsys, shop):
    _, out, _ = run(capsys, "--stock", shop["stock"], "--sales", shop["sales"], "--count", shop["count"], "--format", "markdown")
    assert out.startswith("# Stock reconciliation")
    assert "| Item |" in out and "|---" in out


def test_only_issues_hides_clean_items(capsys, shop):
    args = ("--stock", shop["stock"], "--sales", shop["sales"],
            "--purchases", shop["purchases"], "--count", shop["count"])
    _, everything, _ = run(capsys, *args)
    _, issues, _ = run(capsys, *args, "--only-issues")
    assert "ITEMS\n" in everything and "Salt 800g" in everything
    section = issues.split("ITEMS NEEDING ATTENTION")[1].split("NAMES THAT")[0]
    assert "Sugar 1kg" in section and "SHORT" in section
    assert "Salt 800g" not in section  # counted exactly, so it is clean


def test_out_dir_writes_csvs_and_markdown(capsys, shop, tmp_path):
    out_dir = tmp_path / "out"
    code, _, err = run(
        capsys, "--stock", shop["stock"], "--sales", shop["sales"],
        "--purchases", shop["purchases"], "--count", shop["count"], "--out-dir", out_dir,
    )
    assert code == 0 and "variance.csv" in err
    rows = list(csv.DictReader(open(out_dir / "variance.csv", encoding="utf-8")))
    sugar = next(r for r in rows if r["item"] == "Sugar 1kg")
    assert (sugar["expected"], sugar["counted"], sugar["variance"], sugar["variance_value"], sugar["flags"]) == (
        "56", "55", "-1", "-150", "SHORT",
    )
    unmatched = list(csv.DictReader(open(out_dir / "unmatched.csv", encoding="utf-8")))
    assert [u["alias"] for u in unmatched] == ["Mystery Item"]
    assert unmatched[0]["item"] == ""  # nothing close, so nothing pre-filled
    assert (out_dir / "report.md").read_text(encoding="utf-8").startswith("# Stock reconciliation")


def test_unmatched_csv_prefills_a_suggestion(capsys, write, tmp_path):
    stock = write("stock.csv", "item,opening\nTea Leaves 190g,10\n")
    sales = write("sales.csv", "item,qty\nGreen Tea Leaves 190g,2\n")
    run(capsys, "--stock", stock, "--sales", sales, "--out-dir", tmp_path / "o")
    (row,) = csv.DictReader(open(tmp_path / "o" / "unmatched.csv", encoding="utf-8"))
    assert row["item"] == "Tea Leaves 190g" and float(row["score"]) >= 0.5


def test_aliases_option(capsys, shop, write):
    aliases = write("aliases.csv", "alias,item\nMystery Item,Salt 800g\n")
    code, out, _ = run(capsys, "--stock", shop["stock"], "--sales", shop["sales"], "--aliases", aliases)
    assert "could not be matched".upper() not in out.upper()


def test_fail_on_issues_exit_code(capsys, shop, write):
    code, _, _ = run(capsys, "--stock", shop["stock"], "--sales", shop["sales"], "--fail-on-issues")
    assert code == 2  # Mystery Item is unmatched
    clean_sales = write("clean.csv", "item,qty\nSugar 1kg,5\n")
    code, _, _ = run(capsys, "--stock", shop["stock"], "--sales", clean_sales, "--fail-on-issues")
    assert code == 0


def test_missing_file_exits_1_with_message(capsys, shop, tmp_path):
    code, out, err = run(capsys, "--stock", shop["stock"], "--sales", tmp_path / "nope.csv")
    assert code == 1 and out == ""
    assert err.startswith("error: file not found")


def test_missing_column_exits_1(capsys, shop, write):
    bad = write("bad.csv", "thing,amount\nSugar,5\n")
    code, _, err = run(capsys, "--stock", shop["stock"], "--sales", bad)
    assert code == 1 and "cannot find a product name column" in err


@pytest.mark.parametrize("flag, value", [("--threshold", "0"), ("--threshold", "1.5"), ("--tolerance", "abc"), ("--tolerance", "-1")])
def test_bad_options_exit_1(capsys, shop, flag, value):
    code, _, err = run(capsys, "--stock", shop["stock"], "--sales", shop["sales"], flag, value)
    assert code == 1 and err.startswith("error:")


def test_empty_stock_sheet_exits_1(capsys, write, shop):
    empty = write("empty_stock.csv", "item,opening\n")
    code, _, err = run(capsys, "--stock", empty, "--sales", shop["sales"])
    assert code == 1 and "no usable stock rows" in err


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


class TestExamples:
    """The bundled example is also documented in the README, so keep it honest."""

    def args(self, examples, *, aliases=True):
        a = ["--stock", examples / "stock.csv", "--sales", examples / "sales.csv",
             "--purchases", examples / "purchases.csv", "--count", examples / "count.csv"]
        return a + (["--aliases", examples / "aliases.csv"] if aliases else [])

    def test_with_aliases(self, capsys, examples):
        code, out, _ = run(capsys, *self.args(examples))
        assert code == 0
        assert "Short: 5 item(s), value -2,036.00" in out
        assert "Over: 2 item(s), value +4,230.00" in out
        assert "Not counted: 1 item(s)" in out
        assert "Cooking Oil 5L" in out  # not in the stock sheet, so still unmatched
        assert "Red Chili Powder 200g" in out  # the one fuzzy match

    def test_without_aliases_three_names_need_attention(self, capsys, examples):
        _, out, _ = run(capsys, *self.args(examples, aliases=False))
        for name in ("Chai Patti 190g", "Masoor Dal 1kg"):
            assert re.search(rf"sales\s+{name}\s+no match", out)
        assert re.search(r"sales\s+Bath Soap\s+ambiguous", out)
