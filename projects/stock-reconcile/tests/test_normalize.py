from decimal import Decimal

import pytest

from stock_reconcile.normalize import format_number, normalize_name, parse_number


class TestParseNumber:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("12", "12"),
            (" 7 ", "7"),
            ("12.5", "12.5"),
            ("-3", "-3"),
            ("(3)", "-3"),
            ("\u22123", "-3"),
            ("1,200", "1200"),
            ("1,200,000", "1200000"),
            ("12,34,567", "1234567"),
            ("1,5", "1.5"),
            ("1,25", "1.25"),
            ("1.200,50", "1200.50"),
            ("1,200.50", "1200.50"),
            ("1 200", "1200"),
        ],
    )
    def test_accepts(self, text, expected):
        assert parse_number(text) == Decimal(expected)

    @pytest.mark.parametrize("text", ["", "  ", "abc", "1.2.3", "NaN", "inf", "12kg"])
    def test_rejects(self, text):
        with pytest.raises(ValueError):
            parse_number(text)

    def test_decimal_arithmetic_is_exact(self):
        assert parse_number("0.1") + parse_number("0.2") == Decimal("0.3")


class TestFormatNumber:
    def test_plain(self):
        assert format_number(Decimal("12.50")) == "12.5"
        assert format_number(Decimal("1200")) == "1,200"
        assert format_number(Decimal("5E+2")) == "500"
        assert format_number(Decimal("0.000")) == "0"

    def test_places(self):
        assert format_number(Decimal("1234.5"), 2) == "1,234.50"
        assert format_number(Decimal("-0.001"), 2) == "0.00"  # never "-0.00"


class TestMeasures:
    @pytest.mark.parametrize(
        "name",
        ["Sugar 1kg", "SUGAR 1 KG", "sugar 1000g", "Sugar 1000 gm", "Sugar 1 kilo", "sugar 1,000 grams"],
    )
    def test_one_kilo_in_any_spelling(self, name):
        assert normalize_name(name).measures == ("1000g",)

    @pytest.mark.parametrize(
        "name", ["Cola 1.5L", "Cola 1.5 ltr", "Cola 1,5 litre", "Cola 1500ml", "COLA 1500 ML"]
    )
    def test_litres_and_millilitres(self, name):
        assert normalize_name(name).measures == ("1500ml",)

    def test_half_kilo(self):
        assert normalize_name("Rice 0.5kg").measures == ("500g",)
        assert normalize_name("Rice 500g").measures == ("500g",)

    def test_pieces(self):
        assert normalize_name("Pens 12 pcs").measures == ("12pc",)

    def test_numbers_glued_to_letters_are_not_sizes(self):
        n = normalize_name("Paper A4")
        assert n.measures == ()
        assert "a4" in n.words

    def test_bare_numbers_stay_as_words(self):
        n = normalize_name("Notebook A4 200 Pages")
        assert n.measures == ()
        assert "200" in n.words

    def test_multiple_measures(self):
        assert normalize_name("Biscuit 6 pcs 100g").measures == ("100g", "6pc")


class TestWords:
    def test_case_punctuation_and_order_are_ignored(self):
        assert normalize_name("Soap, BATH!").words == normalize_name("bath soap").words

    def test_plurals_and_stopwords(self):
        assert normalize_name("Biscuits of the Family Pack").words == normalize_name("Biscuit Family Pack").words

    def test_double_s_is_not_stemmed(self):
        assert "glass" in normalize_name("Glass Cleaner").words

    def test_ordered_keeps_original_order(self):
        assert normalize_name("Tooth Paste").ordered == ("tooth", "paste")

    def test_unicode_letters_survive(self):
        assert normalize_name("چینی 1kg").words == ("چینی",)

    def test_spacing_variants_share_a_key(self):
        a, b = normalize_name("Dish Wash Bar 250g"), normalize_name("Dishwash Bar 250 g")
        assert set(a.keys) & set(b.keys)

    def test_word_order_variants_share_a_key(self):
        a, b = normalize_name("Bath Soap 100g"), normalize_name("Soap Bath 100 g")
        assert set(a.keys) & set(b.keys)

    def test_different_sizes_never_share_a_key(self):
        a, b = normalize_name("Rice 5kg"), normalize_name("Rice 10kg")
        assert not set(a.keys) & set(b.keys)
