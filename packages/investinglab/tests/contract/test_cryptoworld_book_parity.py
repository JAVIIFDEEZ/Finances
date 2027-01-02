"""Parity with CryptoWorld: the same decorrelated book of finalists.

``fixtures/parity/cryptoworld_book.json`` holds what CryptoWorld's own
``decorrelate_finalists`` did (``scripts/record_parity.py`` ran it) with three SYNTHETIC
families of returns per bar: three sources, six noisy clones of them (some inverted), one
that never traded, one too short to compare and one with fewer bars, and a score each (one
family with a tie). Each family is run with three thresholds.

The same returns and scores must keep the same strategies here, in the same order, and set
the same ones aside as variants of the same strategy, with the same correlation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.search import decorrelated_book

PARITY: dict[str, Any] = json.loads(
    (
        Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_book.json"
    ).read_text(encoding="utf-8")
)
CASES = [(family, run) for family in PARITY["families"] for run in family["runs"]]
DECIMALS = 3
"""What CryptoWorld rounds a correlation to."""


@pytest.mark.parametrize(
    ("family", "run"),
    CASES,
    ids=[f"{i // 3}-{run['threshold']}" for i, (_, run) in enumerate(CASES)],
)
def test_the_book_is_cryptoworlds(family: dict[str, Any], run: dict[str, Any]) -> None:
    returns = [np.asarray(s, dtype=float) for s in family["series"]]

    book = decorrelated_book(returns, family["scores"], run["threshold"])

    assert list(book.kept) == run["kept"]
    variants = [[v.position, v.of, round(v.correlation, DECIMALS)] for v in book.variants]
    assert variants == run["dropped"]
    assert [[v.position for v in book.variants_of(k)] for k in book.kept] == run["variants"]


def test_the_families_have_ties_flat_short_and_inverted_strategies() -> None:
    scores = [family["scores"] for family in PARITY["families"]]
    dropped = [d for _, run in CASES for d in run["dropped"]]

    assert any(len(set(s)) < len(s) for s in scores)
    assert all(not any(family["series"][-3]) for family in PARITY["families"])
    assert all(len(family["series"][-2]) < 20 for family in PARITY["families"])
    assert any(correlation < 0 for *_, correlation in dropped)
    assert {run["threshold"] for _, run in CASES} == {0.5, 0.7, 0.9}
