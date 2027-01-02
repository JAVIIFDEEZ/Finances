"""The record of predictions over HTTP: history and track record (ADR-0070, ADR-0071).

The calls are SYNTHETIC: written straight into the in-memory store, as the worker would keep
and resolve them, with outcomes chosen to hit or miss.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from investinglab.analytics.conformal import PredictionSet
from investinglab.analytics.direction import Call, Verdict
from investinglab.analytics.scoring import BrierSkill, base_rates, brier_skill
from investinglab.domain.predictions import PredictionRecord, Resolution, Status
from investinglab.domain.time import Frequency
from investinglab_api.app import create_app
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.config import Settings
    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryPredictionStore

    type Body = dict[str, Any]

HISTORY = "/api/v1/predictions"
TRACK = "/api/v1/predictions/track-record"
FIRST = pd.Timestamp("2026-01-05")
"""The first session called: calls are made daily from it on."""


def _record(day: int, **changes: object) -> PredictionRecord:
    """A SYNTHETIC daily call ``day`` sessions after the first, one bar ahead, up."""
    bar = FIRST + pd.Timedelta(days=day)
    base = PredictionRecord(
        symbol="SYN/USDT",
        frequency=Frequency.DAY_1,
        horizon=1,
        bar=bar,
        close=100.0,
        call=Call.UP,
        probability=0.62,
        verdict=Verdict.WEAK,
        promised=0.6,
        made_at=datetime(2026, 1, 6, 0, 5, tzinfo=UTC) + timedelta(days=day),
        continuous=True,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


def _outcome(record: PredictionRecord, end: float) -> Resolution:
    """Its outcome: the bar it is about closes at ``end`` (it was called at 100)."""
    return Resolution(Status.RESOLVED, target=record.target, start=record.close, end=end)


def _keep(
    client: TestClient,
    store: InMemoryPredictionStore,
    record: PredictionRecord,
    outcome: Resolution | None = None,
    owner: str = "local",
) -> None:
    """Keep a call, and its outcome if it has one, as the worker would."""
    assert client.portal is not None
    stored, _ = client.portal.call(store.record, owner, record)
    if outcome is not None:
        client.portal.call(store.settle, owner, stored.id, outcome)


# ── History ─────────────────────────────────────────────────────────────────


def test_the_history_lists_the_latest_calls_first_with_their_outcomes(
    client: TestClient, predictions: InMemoryPredictionStore
) -> None:
    missed, right, waiting = _record(0), _record(1), _record(2)
    _keep(client, predictions, missed, _outcome(missed, 99.0))
    _keep(client, predictions, right, _outcome(right, 101.0))
    _keep(client, predictions, waiting)
    _keep(client, predictions, _record(3, symbol="OTHER/USDT"))

    found = client.get(HISTORY).json()
    some = client.get(HISTORY, params={"symbol": "SYN/USDT", "limit": 2}).json()

    assert found["total"] == 4
    assert [call["bar"] for call in found["calls"]] == [
        "2026-01-08",
        "2026-01-07",
        "2026-01-06",
        "2026-01-05",
    ]
    hit = found["calls"][2]
    assert (hit["call"], hit["verdict"], hit["promised"]) == ("up", "weak", 0.6)
    assert hit["due"] == "2026-01-08T00:00:00Z"  # the bar it is about, closed
    assert hit["outcome"] == {
        "status": "resolved",
        "target": "2026-01-07",
        "start": 100.0,
        "end": 101.0,
        "change": pytest.approx(0.01),
        "up": True,
        "revised": False,
        "hit": True,
        "covered": None,  # no conformal set
    }
    assert found["calls"][3]["outcome"]["hit"] is False
    assert found["calls"][1]["outcome"] == {
        "status": "pending",
        "target": None,
        "start": None,
        "end": None,
        "change": None,
        "up": None,
        "revised": False,
        "hit": None,
        "covered": None,
    }
    assert some["total"] == 3
    assert [call["bar"] for call in some["calls"]] == ["2026-01-07", "2026-01-06"]


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 501}, {"symbol": ""}], ids=["none", "too-many", "blank"]
)
def test_a_history_request_is_checked(client: TestClient, params: Body) -> None:
    assert client.get(HISTORY, params=params).status_code == 422


# ── Track record ────────────────────────────────────────────────────────────


def test_calls_that_keep_missing_what_they_promised_have_drifted(
    client: TestClient, predictions: InMemoryPredictionStore
) -> None:
    for day in range(12):
        record = _record(day)
        _keep(client, predictions, record, _outcome(record, 99.0))
    _keep(client, predictions, _record(12))

    found = client.get(TRACK).json()

    assert (found["recorded"], found["pending"], found["resolved"]) == (13, 1, 12)
    assert (found["decided"], found["abstained"], found["gaps"], found["lost"]) == (12, 0, 0, 0)
    hits = found["hits"]
    assert (hits["calls"], hits["hits"], hits["rate"]) == (12, 0, 0.0)
    assert hits["promised"] == pytest.approx(0.6)
    assert hits["gap"] == pytest.approx(-0.6)
    assert hits["p_value"] == pytest.approx(0.4**12)  # all of them missing, had each hit 60 %
    assert hits["low"] == 0.0
    assert 0.0 < hits["high"] < 0.3
    assert found["drift"] == "drift"
    assert (found["min_calls"], found["watch_level"], found["drift_level"]) == (10, 0.05, 0.01)
    assert [group["verdict"] for group in found["by_verdict"]] == ["weak"]
    assert [group["symbol"] for group in found["by_symbol"]] == ["SYN/USDT"]
    assert len(found["windows"]) == 8
    assert found["windows"][0]["first"] == "2026-01-06T00:05:00Z"
    assert sum(window["hits"]["calls"] for window in found["windows"]) == 12
    assert found["coverage"] is None
    assert found["undercovers"] is None


def test_only_calls_that_do_not_overlap_are_counted_as_trials(
    client: TestClient, predictions: InMemoryPredictionStore
) -> None:
    for day in range(5):  # three bars ahead each, called on consecutive days
        record = _record(day, horizon=3)
        _keep(client, predictions, record, _outcome(record, 101.0))

    found = client.get(TRACK).json()

    assert found["decided"] == 5
    assert found["hits"]["calls"] == 2  # the 5th and the 8th; the others share their returns
    assert found["drift"] == "insufficient"


def test_the_conformal_sets_are_judged_against_what_they_guaranteed(
    client: TestClient, predictions: InMemoryPredictionStore
) -> None:
    for day, end in enumerate([101.0, 99.0]):
        record = _record(day, prediction_set=PredictionSet(up=True, down=False), alpha=0.1)
        _keep(client, predictions, record, _outcome(record, end))
    neutral = _record(2, call=Call.NEUTRAL)
    _keep(client, predictions, neutral, _outcome(neutral, 101.0))

    found = client.get(TRACK, params={"symbol": "SYN/USDT"}).json()
    listed = client.get(HISTORY).json()["calls"]

    assert found["symbol"] == "SYN/USDT"
    assert (found["decided"], found["abstained"]) == (2, 1)
    coverage = found["coverage"]
    assert (coverage["calls"], coverage["covered"], coverage["promised"]) == (2, 1, 0.9)
    assert coverage["p_value"] == pytest.approx(1 - 0.9**2)  # one or none, had each covered 90 %
    assert found["undercovers"] is False
    assert [call["outcome"]["covered"] for call in listed] == [None, False, True]


def test_without_calls_nothing_is_measured(client: TestClient) -> None:
    found = client.get(TRACK).json()

    assert found["recorded"] == 0
    assert (found["hits"], found["coverage"], found["undercovers"]) == (None, None, None)
    assert found["drift"] == "insufficient"
    assert (found["by_verdict"], found["by_symbol"], found["windows"]) == ([], [], [])
    assert (found["skill"], found["reliability"], found["followed"]) == (None, [], None)
    assert client.get(HISTORY).json() == {"total": 0, "calls": []}


def test_the_record_scores_the_probabilities_and_what_following_the_calls_returned(
    client: TestClient, predictions: InMemoryPredictionStore
) -> None:
    ends = [101.0, 102.0, 99.0, 101.0, 98.0, 103.0]  # rises of 1 %, 2 %, 1 % and 3 %
    for day, end in enumerate(ends):
        down = end < 100.0 and day == 4  # one call down, right
        record = _record(day, call=Call.DOWN, probability=0.3) if down else _record(day)
        _keep(client, predictions, record, _outcome(record, end))

    found = client.get(TRACK).json()
    model = predictions_skill(ends)

    skill = found["skill"]
    assert skill["calls"] == 6
    assert skill["brier"] == pytest.approx(model.brier)
    assert skill["reference"] == pytest.approx(model.reference)
    assert skill["skill"] == pytest.approx(model.skill)
    assert skill["mean_difference"] == pytest.approx(model.test.mean)
    assert skill["p_value"] == pytest.approx(model.test.p_value)
    assert [band["calls"] for band in found["reliability"]] == [1, 5]  # 0.3 and 0.62
    band = found["reliability"][1]
    assert (band["low"], band["high"]) == pytest.approx((0.6, 0.8))
    assert band["mean_probability"] == pytest.approx(0.62)
    assert band["frequency"] == pytest.approx(4 / 5)  # four of the five "up" rose
    assert band["frequency_low"] < 0.8 < band["frequency_high"]
    followed = found["followed"]
    gained = [0.01, 0.02, -0.01, 0.01, 0.02, 0.03]  # short on the fall of 2 %
    assert followed["calls"] == 6
    assert followed["followed"] == pytest.approx(sum(gained) / 6)
    assert followed["held"] == pytest.approx(sum(e / 100 - 1 for e in ends) / 6)
    assert followed["excess"] == pytest.approx(followed["followed"] - followed["held"])
    assert followed["break_even"] == pytest.approx(followed["followed"])
    assert 0 < followed["followed_p_value"] < 0.5


def predictions_skill(ends: list[float]) -> BrierSkill:
    """The skill the record should publish for these calls (the fifth one down, at 0.3)."""
    probabilities = [0.3 if day == 4 else 0.62 for day in range(len(ends))]
    rose = [end > 100.0 for end in ends]
    found = brier_skill(probabilities, rose, base_rates(rose))
    assert found is not None
    return found


# ── Owners and the database ─────────────────────────────────────────────────


def test_each_owner_reads_only_their_own_calls(
    toolkit: AsyncToolkit, core_settings: Settings, predictions: InMemoryPredictionStore
) -> None:
    def client_of(owner: str) -> TestClient:
        return TestClient(
            create_app(
                ApiSettings(local_owner=owner),
                core_settings=core_settings,
                toolkit=toolkit,
                prediction_store=predictions,
            )
        )

    with client_of("ana") as ana, client_of("bea") as bea:
        record = _record(0)
        _keep(ana, predictions, record, _outcome(record, 101.0), owner="ana")

        assert ana.get(HISTORY).json()["total"] == 1
        assert bea.get(HISTORY).json()["total"] == 0
        assert bea.get(TRACK).json()["recorded"] == 0


@pytest.fixture
def stateless(toolkit: AsyncToolkit, core_settings: Settings) -> Iterator[TestClient]:
    """The API as it runs with no database configured."""
    with TestClient(
        create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)
    ) as client:
        yield client


@pytest.mark.parametrize("url", [HISTORY, TRACK])
def test_without_a_database_the_record_is_unavailable(stateless: TestClient, url: str) -> None:
    response = stateless.get(url)

    assert response.status_code == 503
    assert response.json()["type"].endswith("#persistence-not-configured")
