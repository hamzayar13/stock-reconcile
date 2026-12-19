"""Normalisation of product names and numbers.

Shop sheets and POS exports spell the same product in many ways
("Sugar 1kg", "SUGAR 1000 g", "sugar 1 KILO"). Everything here exists to
reduce those spellings to one canonical form that can be compared safely.

The most important rule: *sizes are part of a product's identity*. "Rice 5kg"
and "Rice 10kg" are different products no matter how similar the words look,
so quantities with units are pulled out of the name and canonicalised
("1 kg" -> "1000g", "1.5 ltr" -> "1500ml") instead of being treated as text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# --------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------


def parse_number(text: str) -> Decimal:
    """Parse a quantity or price the way spreadsheets and POS exports write it.

    Accepts thousands separators ("1,200", "12,34,567"), a decimal comma
    ("1,5"), accounting negatives ("(3)") and the Unicode minus sign.
    A single comma followed by exactly three digits is a thousands separator.
    Raises ValueError for anything that is not a finite number.
    """
    s = text.replace("\u00a0", " ").strip().replace(" ", "")
    if not s:
        raise ValueError("empty number")
    s = s.replace("\u2212", "-")

    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]

    if "," in s and "." in s:
        # Whichever mark comes last is the decimal mark.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        if s.count(",") == 1 and len(tail) != 3 and head.lstrip("+-").isdigit():
            s = head + "." + tail  # decimal comma: 1,5 or 1,25
        else:
            s = s.replace(",", "")  # thousands separators: 1,200 or 12,34,567

    try:
        value = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"not a number: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"not a number: {text!r}")
    return -value if negative else value


def format_number(value: Decimal, places: int | None = None) -> str:
    """Format a Decimal for display: no exponent, no trailing zeros by default."""
    if places is not None:
        quantised = value.quantize(Decimal(1).scaleb(-places))
        if quantised == 0:
            quantised = abs(quantised)
        return format(quantised, f",.{places}f")
    if value == 0:
        return "0"
    return format(value.normalize(), ",f")


def _plain(value: Decimal) -> str:
    """Decimal as plain digits with no grouping, e.g. Decimal('5E+2') -> '500'."""
    return format(value.normalize(), "f")


# --------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------

# spelling -> (canonical unit, multiplier into that unit)
_UNITS: dict[str, tuple[str, Decimal]] = {}


def _register(spellings: str, unit: str, factor: str) -> None:
    for spelling in spellings.split():
        _UNITS[spelling] = (unit, Decimal(factor))


_register("kg kgs kilo kilos kilogram kilograms", "g", "1000")
_register("g gm gms gr gram grams grm", "g", "1")
_register("mg mgs milligram milligrams", "g", "0.001")
_register("l lt ltr ltrs litre litres liter liters", "ml", "1000")
_register("ml mls millilitre millilitres milliliter milliliters", "ml", "1")
_register("pc pcs pce piece pieces", "pc", "1")

_MEASURE_RE = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*("
    + "|".join(sorted(_UNITS, key=len, reverse=True))
    + r")(?!\w)"
)

_STOPWORDS = frozenset({"the", "of", "and", "for", "with"})


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class NormalizedName:
    """A product name reduced to comparable parts."""

    raw: str
    words: tuple[str, ...]  # sorted, lower-cased, lightly stemmed
    measures: tuple[str, ...]  # sorted canonical sizes, e.g. ("1500ml",)
    ordered: tuple[str, ...] = ()  # the same words in their original order

    @property
    def identity(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Same words in any order, e.g. "Soap Bath 100g" == "Bath Soap 100g"."""
        return (self.words, self.measures)

    @property
    def squashed_identity(self) -> tuple[str, tuple[str, ...]]:
        """Same letters ignoring spaces, e.g. "Tooth Paste" == "Toothpaste"."""
        return ("".join(self.ordered), self.measures)

    @property
    def keys(self) -> tuple:
        """Every identity under which this name counts as an exact match."""
        return (self.identity, self.squashed_identity)


def _stem(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def normalize_name(raw: str) -> NormalizedName:
    """Reduce a product name to lower-case words plus canonical sizes."""
    text = unicodedata.normalize("NFKC", raw).casefold()

    measures: list[str] = []

    def take(match: re.Match[str]) -> str:
        unit, factor = _UNITS[match.group(2)]
        try:
            amount = parse_number(match.group(1)) * factor
        except ValueError:  # pragma: no cover - regex only admits digits
            return match.group(0)
        measures.append(_plain(amount) + unit)
        return " "

    text = _MEASURE_RE.sub(take, text)
    words = [
        _stem(w)
        for w in re.findall(r"[^\W_]+", text)
        if w not in _STOPWORDS
    ]
    return NormalizedName(
        raw=raw,
        words=tuple(sorted(words)),
        measures=tuple(sorted(measures)),
        ordered=tuple(words),
    )
