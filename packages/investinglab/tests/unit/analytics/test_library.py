"""The library of published rules (ADR-0072), on REAL candles and on a SYNTHETIC world.

Each rule is a valid strategy with its own hash, keeps it through its JSON form, says where
it was published, and trades: a rule that never fires would be a name without a strategy.
"""

from __future__ import annotations

import numpy as np
import pytest

from investinglab.analytics.search import (
    CLASSICS,
    LIBRARY,
    STRATEGIES,
    Family,
    StrategyDirection,
    StrategySpec,
    named_strategy,
)
from investinglab.domain.null_worlds import null_series
from investinglab.domain.strategy import backtest_strategy
from support.worlds import bitcoin_daily

WORLD_SEED = 20261211


def test_the_classics_come_first_as_they_are() -> None:
    names = list(STRATEGIES)
    assert names[: len(CLASSICS)] == list(CLASSICS)
    for name, spec in CLASSICS.items():
        assert STRATEGIES[name].spec is spec
        assert STRATEGIES[name].classic
    assert not any(entry.classic for entry in LIBRARY.values())
    assert set(LIBRARY).isdisjoint(CLASSICS)


def test_the_library_is_large_and_covers_every_family() -> None:
    assert len(LIBRARY) >= 40
    assert {entry.family for entry in STRATEGIES.values()} == set(Family)


def test_every_rule_has_its_own_hash() -> None:
    hashes = [entry.spec.definition_hash for entry in STRATEGIES.values()]
    assert len(set(hashes)) == len(hashes)


@pytest.mark.parametrize("name", list(LIBRARY))
def test_a_rule_keeps_its_meaning_through_its_json_form(name: str) -> None:
    entry = LIBRARY[name]
    assert entry.name == name
    again = StrategySpec.from_dict(entry.spec.to_dict())
    assert again == entry.spec
    assert again.definition_hash == entry.spec.definition_hash


@pytest.mark.parametrize("name", list(STRATEGIES))
def test_a_rule_says_where_it_was_published(name: str) -> None:
    entry = STRATEGIES[name]
    assert len(entry.origin) > 20
    assert entry.approximation is None or entry.approximation.endswith(".")


def test_only_the_rules_published_both_ways_short() -> None:
    both = {name for name, entry in LIBRARY.items() if entry.spec.trades_short}
    assert both == {"parabolic_sar_reversal", "four_week_rule"}
    assert all(LIBRARY[name].spec.direction is StrategyDirection.BOTH for name in both)


def test_a_rule_is_found_by_its_name() -> None:
    assert named_strategy("connors_rsi2") is LIBRARY["connors_rsi2"].spec
    assert named_strategy("sma_crossover") is CLASSICS["sma_crossover"]
    with pytest.raises(KeyError, match="Unknown strategy 'nope'"):
        named_strategy("nope")


def test_connors_rsi2_is_the_published_rule() -> None:
    data = LIBRARY["connors_rsi2"].spec.to_dict()
    assert data == {
        "entry": {
            "combine": "AND",
            "conditions": [
                {"type": "threshold", "indicator": "RSI", "params": {"window": 2}, "op": "lt",
                 "threshold": 10.0},
                {"type": "compare", "a": {"indicator": "PRICE", "params": {}},
                 "b": {"indicator": "SMA", "params": {"window": 200}}, "op": "above"},
            ],
        },
        "exit": {
            "combine": "AND",
            "conditions": [
                {"type": "cross", "a": {"indicator": "PRICE", "params": {}},
                 "b": {"indicator": "SMA", "params": {"window": 5}}, "op": "cross_above"},
            ],
        },
    }  # fmt: skip


def test_the_turtles_stop_two_atrs_away() -> None:
    for name in ("turtle_20_10", "turtle_55_20"):
        risk = LIBRARY[name].spec.risk
        assert risk is not None
        assert risk.atr_stop_mult == pytest.approx(2.0)


def test_every_rule_trades_on_a_synthetic_world() -> None:
    """A SYNTHETIC bootstrap of REAL daily candles, long enough to warm an SMA(200) up."""
    world = null_series(
        bitcoin_daily(), "bootstrap", rng=np.random.default_rng(WORLD_SEED), length=1500
    )
    assert world.source.provider == "synthetic"
    silent = [
        name
        for name, entry in STRATEGIES.items()
        if len(backtest_strategy(world, entry.spec).trades) < 2
    ]
    assert silent == []


def test_the_rules_trade_on_real_candles() -> None:
    """On the REAL candles of 2025 most rules trade; the slow ones may not have warmed up."""
    series = bitcoin_daily()
    trading = sum(
        len(backtest_strategy(series, entry.spec).trades) > 0 for entry in STRATEGIES.values()
    )
    assert trading >= len(STRATEGIES) - 3
