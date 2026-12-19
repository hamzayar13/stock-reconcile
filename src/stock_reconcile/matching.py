"""Match names found in sales/purchase/count files to items in the stock sheet.

Resolution order for each name:

1. the alias file (the shop owner's own, explicit mappings always win);
2. an exact match after normalisation (case, spacing, units, plurals);
3. a fuzzy match, accepted only when it is clearly better than the runner-up.

Anything else is reported as unmatched (with suggestions) or ambiguous (with the
competing candidates) and is *never* silently guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Iterable, Mapping

from .normalize import NormalizedName, normalize_name

DEFAULT_THRESHOLD = 0.85
DEFAULT_MARGIN = 0.05
MIN_SUGGESTION = 0.5


@lru_cache(maxsize=65536)
def token_similarity(x: str, y: str) -> float:
    """Similarity of two single words, 0.0 when they are too different."""
    if x == y:
        return 1.0
    # Tokens with digits ("a4", "200", "x12") must match exactly: "200" and
    # "2000" are close as text but very different as numbers.
    if any(c.isdigit() for c in x) or any(c.isdigit() for c in y):
        return 0.0
    shorter, longer = sorted((x, y), key=len)
    if len(shorter) >= 3 and longer.startswith(shorter):
        return 0.9  # abbreviation: "choc" / "chocolate"
    ratio = SequenceMatcher(None, x, y).ratio()
    return ratio if ratio >= 0.8 else 0.0


def _soft_dice(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    """Dice coefficient where near-identical words count as (partial) hits."""
    if not a or not b:
        return 0.0
    pairs = []
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            sim = token_similarity(x, y)
            if sim:
                pairs.append((sim, i, j))
    pairs.sort(reverse=True)
    used_a: set[int] = set()
    used_b: set[int] = set()
    total = 0.0
    for sim, i, j in pairs:
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        total += sim
    return 2 * total / (len(a) + len(b))


def name_similarity(a: NormalizedName, b: NormalizedName) -> float:
    """Score 0..1 for how likely two normalised names are the same product."""
    if a.measures and b.measures and a.measures != b.measures:
        return 0.0  # different sizes are different products, whatever the words
    if set(a.keys) & set(b.keys):
        return 1.0
    # If only one side states a size we cannot be sure: small penalty.
    factor = 0.9 if bool(a.measures) != bool(b.measures) else 1.0
    return _soft_dice(a.words, b.words) * factor


@dataclass(frozen=True)
class Candidate:
    item: str
    score: float


@dataclass(frozen=True)
class MatchResult:
    name: str
    status: str  # "matched" | "unmatched" | "ambiguous"
    item: str | None = None
    method: str = ""  # "alias" | "exact" | "fuzzy" for matched results
    score: float = 0.0
    candidates: tuple[Candidate, ...] = field(default_factory=tuple)


class Matcher:
    """Resolve free-text product names against a fixed list of stock items."""

    def __init__(
        self,
        items: Iterable[str],
        aliases: Mapping[str, str] | None = None,
        *,
        threshold: float = DEFAULT_THRESHOLD,
        margin: float = DEFAULT_MARGIN,
        min_suggestion: float = MIN_SUGGESTION,
    ) -> None:
        self.items = list(items)
        self.threshold = threshold
        self.margin = margin
        self.min_suggestion = min_suggestion
        self._norm = {item: normalize_name(item) for item in self.items}
        # Every spelling-insensitive key -> the one stock item it identifies.
        # A key shared by two different items (e.g. "Tooth Paste" and
        # "Toothpaste" both in the sheet) is disabled and recorded, so we never
        # guess between them.
        self._exact: dict[tuple, str | None] = {}
        self.look_alikes: list[tuple[str, str]] = []
        for item in self.items:
            for key in self._norm[item].keys:
                previous = self._exact.get(key, item)
                if previous == item:
                    self._exact[key] = item
                else:
                    if previous is not None:
                        self.look_alikes.append((previous, item))
                    self._exact[key] = None
        self._aliases: dict[tuple, str] = {}
        self.alias_problems: list[str] = []
        for alias, target in (aliases or {}).items():
            item = self._lookup(normalize_name(target))
            if item is None:
                self.alias_problems.append(
                    f"alias {alias!r} points to {target!r}, which is not in the stock sheet"
                )
            else:
                for key in normalize_name(alias).keys:
                    self._aliases[key] = item
        self._cache: dict[str, MatchResult] = {}

    def resolve(self, name: str) -> MatchResult:
        cached = self._cache.get(name)
        if cached is None:
            cached = self._cache[name] = self._resolve(name)
        return cached

    def _lookup(self, norm: NormalizedName) -> str | None:
        for key in norm.keys:
            item = self._exact.get(key)
            if item is not None:
                return item
        return None

    def _resolve(self, name: str) -> MatchResult:
        norm = normalize_name(name)
        for key in norm.keys:
            if key in self._aliases:
                return MatchResult(name, "matched", self._aliases[key], "alias", 1.0)
        exact = self._lookup(norm)
        if exact is not None:
            return MatchResult(name, "matched", exact, "exact", 1.0)

        scored = sorted(
            ((name_similarity(norm, self._norm[item]), item) for item in self.items),
            key=lambda pair: (-pair[0], pair[1]),
        )
        top = tuple(
            Candidate(item, round(score, 3))
            for score, item in scored
            if score >= self.min_suggestion
        )[:3]
        if not top or top[0].score < self.threshold:
            return MatchResult(name, "unmatched", candidates=top)

        best = top[0]
        close = tuple(c for c in top if c.score >= best.score - self.margin)
        if len(close) > 1:
            return MatchResult(name, "ambiguous", candidates=close)
        return MatchResult(name, "matched", best.item, "fuzzy", best.score)
