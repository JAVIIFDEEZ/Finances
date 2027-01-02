"""Resolving an owner's due calls on SYNTHETIC series (ADR-0070, ADR-0071)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.direction import Call, Verdict
from investinglab.domain.predictions import PredictionRecord, Status
from investinglab.domain.time import Frequency
from investinglab.ports.predictions import OutcomeExistsError
from investinglab.services.market_data import DataUnavailableError
from investinglab.services.predictions import Settlement, settle_due
from support.factories import make_series
from support.repositories import InMemoryPredictionStore

if TYPE_CHECKING:
    from uuid import UUID

    from investinglab.domain.predictions import Resolution
    from investinglab.domain.series import PriceSeries

OWNER = "alice"
HOURS = pd.date_range("2026-01-05", periods=40, freq="h", tz="UTC")
NOW = datetime(2026, 1, 6, 12, tzinfo=UTC)
"""After 30 of the 40 hours have closed: the series the source serves stops there."""


def _record(**changes: object) -> PredictionRecord:
    base = PredictionRecord(
        symbol="SYN",
        frequency=Frequency.HOUR_1,
        horizon=5,
        bar=HOURS[10],
        close=110.0,
        call=Call.UP,
        probability=0.62,
        verdict=Verdict.EDGE,
        promised=0.58,
        made_at=HOURS[11].to_pydatetime(),
        continuous=True,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


class Source:
    """A SYNTHETIC hourly series per symbol, counting what is asked.

    It ends at ``last``: by default the last bar closed at :data:`NOW` (11:00 on the 6th).
    """

    def __init__(
        self, *, failing: frozenset[str] = frozenset(), drop: int | None = None, last: int = 35
    ) -> None:
        self.asked: list[tuple[str, Frequency, pd.Timestamp]] = []
        self._failing = failing
        self._drop = drop
        self._last = last

    async def __call__(self, symbol: str, frequency: Frequency, start: pd.Timestamp) -> PriceSeries:
        self.asked.append((symbol, frequency, start))
        if symbol in self._failing:
            raise DataUnavailableError(f"{symbol}: the source did not answer", ())
        index = HOURS[: self._last + 1]
        prices = np.arange(len(index), dtype=np.float64) + 100.0
        if self._drop is not None:
            keep = np.arange(len(index)) != self._drop
            index, prices = index[keep], prices[keep]
        return make_series(prices, symbol=symbol, index=index, frequency=Frequency.HOUR_1)


async def _keep(store: InMemoryPredictionStore, *records: PredictionRecord) -> list[UUID]:
    return [(await store.record(OWNER, record))[0].id for record in records]


async def test_the_due_calls_are_resolved_and_kept_one_series_per_symbol() -> None:
    store = InMemoryPredictionStore()
    await _keep(
        store,
        _record(),  # due 16:00 on the 5th: resolved on 15:00
        _record(bar=HOURS[12], made_at=HOURS[13].to_pydatetime()),
        _record(bar=HOURS[33], made_at=NOW),  # about 14:00 on the 6th: due at 15:00
    )
    source = Source()

    found = await settle_due(store, OWNER, source, now=NOW)

    assert found == Settlement(resolved=2, pending=1)
    assert found.settled == 2
    assert source.asked == [("SYN", Frequency.HOUR_1, HOURS[10])]  # once, from its oldest bar
    history = await store.history(OWNER)
    outcomes = [(stored.record.bar, resolution.status) for stored, resolution in history]
    assert outcomes == [
        (HOURS[10], Status.RESOLVED),
        (HOURS[12], Status.RESOLVED),
        (HOURS[33], Status.PENDING),
    ]
    first = history[0][1]
    assert (first.target, first.start, first.end) == (HOURS[15], 110.0, 115.0)


async def test_a_call_whose_bar_has_not_come_waits_and_is_looked_at_again() -> None:
    store = InMemoryPredictionStore()
    # A market that closes: due no sooner than 07:00 (five bars on), but it closed at 04:00.
    await _keep(store, _record(bar=HOURS[25], continuous=False, made_at=HOURS[26].to_pydatetime()))

    found = await settle_due(store, OWNER, Source(last=28), now=NOW)

    assert (found.settled, found.pending) == (0, 1)
    assert found.retry_at == NOW + timedelta(hours=1)  # five hours late: a bar
    assert (await store.pending(OWNER))[0].record.bar == HOURS[25]


async def test_a_source_that_fails_leaves_its_calls_pending_never_lost() -> None:
    store = InMemoryPredictionStore()
    await _keep(store, _record(), _record(symbol="OTHER"))

    found = await settle_due(store, OWNER, Source(failing=frozenset({"SYN"})), now=NOW)

    assert (found.resolved, found.pending, found.failed) == (1, 1, ("SYN",))
    assert found.retry_at is not None
    assert [call.record.symbol for call in await store.pending(OWNER)] == ["SYN"]


@pytest.mark.parametrize(
    ("drop", "status"),
    [(15, Status.GAP), (10, Status.LOST)],
    ids=["the bar it is about is missing", "the bar called is gone"],
)
async def test_gaps_and_lost_calls_are_final(drop: int, status: Status) -> None:
    store = InMemoryPredictionStore()
    await _keep(store, _record())

    found = await settle_due(store, OWNER, Source(drop=drop), now=NOW)

    assert (found.gaps, found.lost, found.pending, found.retry_at) == (
        int(status is Status.GAP),
        int(status is Status.LOST),
        0,
        None,
    )
    assert (await store.history(OWNER))[0][1].status is status


async def test_an_outcome_kept_meanwhile_by_another_pass_is_left_alone() -> None:
    class Raced(InMemoryPredictionStore):
        async def settle(self, owner: str, call: UUID, resolution: Resolution) -> None:
            await super().settle(owner, call, resolution)
            raise OutcomeExistsError("kept by another pass")

    store = Raced()
    await _keep(store, _record())

    found = await settle_due(store, OWNER, Source(), now=NOW)

    assert (found.settled, found.pending) == (0, 0)
    assert (await store.history(OWNER))[0][1].status is Status.RESOLVED


async def test_another_owners_calls_are_not_looked_at() -> None:
    store = InMemoryPredictionStore()
    await store.record("bob", _record())
    source = Source()

    found = await settle_due(store, OWNER, source, now=NOW)

    assert found == Settlement()
    assert source.asked == []
