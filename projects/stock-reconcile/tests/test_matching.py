import pytest

from stock_reconcile.matching import Matcher, name_similarity, token_similarity
from stock_reconcile.normalize import normalize_name

STOCK = [
    "Basmati Rice 5kg",
    "Basmati Rice 10kg",
    "Bath Soap 100g",
    "Bath Soap 150g",
    "Cola 1.5L",
    "Cola 500ml",
    "Dish Wash Bar 250g",
    "Toothpaste 100g",
    "Red Chilli Powder 200g",
    "Surf Powder 1kg",
    "Notebook A4 200 Pages",
    "Notebook A4 2000 Pages",
]


@pytest.fixture
def matcher():
    return Matcher(STOCK)


def resolve(matcher, name):
    return matcher.resolve(name)


class TestExactMatches:
    @pytest.mark.parametrize(
        "name, item",
        [
            ("basmati rice 5 KG", "Basmati Rice 5kg"),
            ("Rice Basmati 5000g", "Basmati Rice 5kg"),
            ("COLA 1.5 LTR", "Cola 1.5L"),
            ("Cola 1500ml", "Cola 1.5L"),
            ("Dishwash Bar 250 gm", "Dish Wash Bar 250g"),
            ("Tooth Paste 100g", "Toothpaste 100g"),
            ("Soap, Bath 150 g", "Bath Soap 150g"),
        ],
    )
    def test_spelling_spacing_units_and_order(self, matcher, name, item):
        result = matcher.resolve(name)
        assert (result.status, result.item, result.method) == ("matched", item, "exact")


class TestSizesAreIdentity:
    def test_different_size_never_matches(self, matcher):
        # Same words, but 7kg is not in the sheet: must not fall back to 5kg or 10kg.
        result = matcher.resolve("Basmati Rice 7kg")
        assert result.status == "unmatched"
        assert result.candidates == ()

    def test_similar_numbers_are_not_similar_words(self):
        assert token_similarity("200", "2000") == 0.0
        assert token_similarity("a4", "a45") == 0.0

    def test_notebook_page_counts_stay_apart(self, matcher):
        assert matcher.resolve("Notebook A4 200 Pages").item == "Notebook A4 200 Pages"
        assert matcher.resolve("Notebook A4 2000 Pages").item == "Notebook A4 2000 Pages"

    def test_cola_sizes_stay_apart(self, matcher):
        assert matcher.resolve("Cola 500 ml").item == "Cola 500ml"
        assert matcher.resolve("Cola 1.5 ltr").item == "Cola 1.5L"


class TestFuzzy:
    def test_typo_is_matched_with_a_score(self, matcher):
        result = matcher.resolve("Red Chili Powder 200g")
        assert result.status == "matched"
        assert result.method == "fuzzy"
        assert result.item == "Red Chilli Powder 200g"
        assert 0.85 <= result.score < 1.0

    def test_abbreviation(self):
        m = Matcher(["Chocolate Biscuit 100g"])
        assert m.resolve("Choc Biscuit 100g").item == "Chocolate Biscuit 100g"

    def test_one_sided_size_is_accepted_when_unambiguous(self):
        m = Matcher(["Surf Powder 1kg"])
        result = m.resolve("Surf Powder")
        assert (result.status, result.item, result.method) == ("matched", "Surf Powder 1kg", "fuzzy")
        assert result.score == pytest.approx(0.9)

    def test_missing_size_with_several_sizes_is_ambiguous(self, matcher):
        result = matcher.resolve("Bath Soap")
        assert result.status == "ambiguous"
        assert {c.item for c in result.candidates} == {"Bath Soap 100g", "Bath Soap 150g"}
        assert result.item is None

    def test_extra_word_is_not_guessed(self):
        m = Matcher(["Tea Leaves 190g"])
        result = m.resolve("Green Tea Leaves 190g")
        assert result.status == "unmatched"
        assert result.candidates[0].item == "Tea Leaves 190g"  # offered as a suggestion

    def test_unrelated_name_has_no_suggestion(self, matcher):
        result = matcher.resolve("Garden Hose 10m")
        assert result.status == "unmatched" and result.candidates == ()

    def test_threshold_is_adjustable(self):
        strict = Matcher(["Red Chilli Powder 200g"], threshold=0.99)
        assert strict.resolve("Red Chili Powder 200g").status == "unmatched"


class TestAliases:
    def test_alias_resolves_unrelated_names(self):
        m = Matcher(["Tea Leaves 190g"], {"Chai Patti 190g": "Tea Leaves 190g"})
        result = m.resolve("chai patti 190 gm")
        assert (result.status, result.item, result.method) == ("matched", "Tea Leaves 190g", "alias")

    def test_alias_beats_fuzzy_and_ambiguity(self):
        m = Matcher(["Bath Soap 100g", "Bath Soap 150g"], {"Bath Soap": "Bath Soap 150g"})
        assert m.resolve("Bath Soap").item == "Bath Soap 150g"

    def test_alias_target_is_found_loosely(self):
        m = Matcher(["Tea Leaves 190g"], {"Chai": "tea leaves 190 gm"})
        assert m.resolve("Chai").item == "Tea Leaves 190g"

    def test_alias_to_unknown_item_is_reported_not_applied(self):
        m = Matcher(["Tea Leaves 190g"], {"Chai": "Coffee 100g"})
        assert m.alias_problems and "Coffee 100g" in m.alias_problems[0]
        assert m.resolve("Chai").status == "unmatched"


class TestLookAlikesInStock:
    def test_two_spellings_of_one_product_are_reported(self):
        m = Matcher(["Tooth Paste 100g", "Toothpaste 100g"])
        assert m.look_alikes == [("Tooth Paste 100g", "Toothpaste 100g")]

    def test_each_still_resolves_by_its_own_spelling(self):
        m = Matcher(["Tooth Paste 100g", "Toothpaste 100g"])
        assert m.resolve("TOOTHPASTE 100 g").item == "Toothpaste 100g"
        assert m.resolve("Paste Tooth 100g").item == "Tooth Paste 100g"

    def test_hyphenated_spelling_goes_to_the_item_with_the_same_words(self):
        m = Matcher(["Tooth Paste 100g", "Toothpaste 100g"])
        result = m.resolve("Tooth-Paste 100g")  # same words as the first item
        assert result.item == "Tooth Paste 100g"


def test_similarity_is_symmetric_and_bounded():
    pairs = [("Bath Soap 100g", "Soap Bath 100g"), ("Red Chili", "Red Chilli"), ("Rice 5kg", "Rice")]
    for a, b in pairs:
        na, nb = normalize_name(a), normalize_name(b)
        assert name_similarity(na, nb) == pytest.approx(name_similarity(nb, na))
        assert 0.0 <= name_similarity(na, nb) <= 1.0


def test_resolve_is_cached(matcher):
    assert matcher.resolve("Cola 500 ml") is matcher.resolve("Cola 500 ml")
