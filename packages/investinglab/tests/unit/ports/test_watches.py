"""The rules of a watched market and of its nights, whatever store keeps it (SYNTHETIC values).

The contract both stores pass is in the API's ``test_repository_contract.py``; here are the
rules of the port and what the in-memory store keeps in its queue (``armed``).
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from investinglab.domain.errors import DomainError
from investinglab.domain.time import Frequency
from investinglab.ports import (
    NIGHT_JOB_KIND,
    NOT_WATCH_PARAMETERS,
    Watch,
    WatchStore,
    check_watch,
    next_night,
)
from support.repositories import InMemoryJobRepository, InMemoryWatchStore

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
ONE = time(1, 0)


def _watch(**changes: object) -> Watch:
    values: dict[str, object] = {
        "id": uuid4(),
        "symbol": "ITX.MC",
        "frequency": Frequency.DAY_1,
        "parameters": {"preset": "fast", "direction": "long"},
        "created_at": NOW,
        "updated_at": NOW,
        "next_night": NOW + timedelta(hours=13),
    }
    values.update(changes)
    return Watch(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 13, 0, 30, tzinfo=UTC), datetime(2026, 12, 13, 1, 0, tzinfo=UTC)),
        (datetime(2026, 12, 13, 1, 30, tzinfo=UTC), datetime(2026, 12, 14, 1, 0, tzinfo=UTC)),
        (datetime(2026, 12, 13, 1, 0, tzinfo=UTC), datetime(2026, 12, 14, 1, 0, tzinfo=UTC)),
        (
            datetime(2026, 12, 13, 1, 30, tzinfo=timezone(timedelta(hours=2))),
            datetime(2026, 12, 13, 1, 0, tzinfo=UTC),
        ),
        (datetime(2026, 12, 31, 23, 59, tzinfo=UTC), datetime(2027, 1, 1, 1, 0, tzinfo=UTC)),
    ],
    ids=["before", "after", "at", "other-zone", "new-year"],
)
def test_the_next_night_is_the_first_one_after_now(now: datetime, expected: datetime) -> None:
    night = next_night(now, ONE)

    assert night == expected
    assert night.tzinfo is UTC


def test_the_time_of_the_night_is_read_in_utc() -> None:
    madrid = timezone(timedelta(hours=1))

    assert next_night(NOW, time(1, 0, tzinfo=madrid)) == next_night(NOW, ONE)


def test_a_present_without_a_time_zone_has_no_next_night() -> None:
    with pytest.raises(DomainError, match="time zone"):
        next_night(datetime(2026, 12, 13, 12, 0), ONE)  # noqa: DTZ001 - what is refused


def test_a_night_searches_the_watched_market_with_its_seed() -> None:
    watch = _watch(frequency=Frequency.HOUR_4)

    assert watch.search(7) == {
        "preset": "fast",
        "direction": "long",
        "symbol": "ITX.MC",
        "frequency": "4h",
        "seed": 7,
    }
    with pytest.raises(DomainError, match="negative"):
        watch.search(-1)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"symbol": "itx.mc"}, "family"),
        ({"symbol": ""}, "family"),
        ({"parameters": {"seed": 3}}, "seed"),
        ({"parameters": {"start": "2020-01-01", "end": None}}, "end, start"),
        ({"last_night": NOW}, "go together"),
        ({"last_job": uuid4()}, "go together"),
        ({"nights": -1}, "negative"),
        ({"skipped": -1}, "negative"),
        ({"nights": 1}, "exactly when"),
        ({"last_night": NOW, "last_job": uuid4()}, "exactly when"),
    ],
    ids=[
        "lower-case",
        "empty",
        "seed",
        "dates",
        "night-alone",
        "job-alone",
        "nights",
        "skipped",
        "nights-without-last",
        "last-without-nights",
    ],
)
def test_a_watch_that_cannot_be_is_refused(changes: dict[str, object], message: str) -> None:
    with pytest.raises(DomainError, match=message):
        _watch(**changes)


def test_what_a_watch_leaves_to_each_night() -> None:
    assert frozenset({"symbol", "frequency", "seed", "start", "end"}) == NOT_WATCH_PARAMETERS
    check_watch({"preset": "thorough", "commission_bps": 5.0})

    for left_out in NOT_WATCH_PARAMETERS:
        with pytest.raises(DomainError, match=left_out):
            check_watch({left_out: None})
    with pytest.raises(DomainError, match="plain JSON"):
        check_watch({"initial_capital": float("nan")})


def test_each_night_is_an_ordinary_laboratory_search() -> None:
    assert NIGHT_JOB_KIND == "laboratory"


def test_the_in_memory_store_is_a_watch_store() -> None:
    assert isinstance(InMemoryWatchStore(InMemoryJobRepository()), WatchStore)


async def test_the_in_memory_queue_holds_one_night_per_watch() -> None:
    store = InMemoryWatchStore(InMemoryJobRepository())
    first = NOW + timedelta(hours=13)

    watch, _ = await store.watch("ana", "itx.mc", Frequency.DAY_1, {}, first_night=first)
    again, created = await store.watch(
        "ana", "ITX.MC", Frequency.DAY_1, {"preset": "balanced"}, first_night=first + timedelta(1)
    )

    assert not created
    assert again.next_night == first  # its night stays
    assert store.armed == {watch.id: ("ana", first)}

    later = first + timedelta(days=1)
    await store.fire("ana", watch.id, seed=1, next_night=later)
    assert store.armed == {watch.id: ("ana", later)}

    del store.armed[watch.id]  # the queue lost it
    await store.watch("ana", "ITX.MC", Frequency.DAY_1, {}, first_night=first)
    assert store.armed == {watch.id: ("ana", later)}  # armed again at its own night

    await store.remove("ana", watch.id)
    assert await store.fire("ana", watch.id, seed=2, next_night=later) is None
    assert store.armed == {}  # the chain ends
