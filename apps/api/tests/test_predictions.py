"""The prediction record over HTTP and in the worker, on SYNTHETIC series (ADR-0070, ADR-0071)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from investinglab.analytics.conformal import PredictionSet
from investinglab.analytics.direction import Call, Verdict
from investinglab.domain.predictions import (
    RESOLVE_GRACE,
    PredictionRecord,
    Resolution,
    Status,
    due,
    next_attempt,
)
from investinglab.domain.time import Frequency
from investinglab_api.app import create_app
from investinglab_api.jobs import HANDLERS, run_job
from investinglab_api.jobs.predictions import Settled, resolve_pending
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from investinglab.config import Settings
    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository, InMemoryPredictionStore

    type Body = dict[str, Any]

DIRECTIONS = "/api/v1/jobs/directions"
PREDICTIONS = "/api/v1/predictions"
OWNER = ApiSettings().local_owner
MADE = datetime(2026, 12, 1, 12, tzinfo=UTC)
"""After every synthetic bar has closed."""


def _direct(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
    body: Body,
) -> Body:
    """Submit a direction job, run it as the worker would (with the record) and read it."""
    submitted = client.post(DIRECTIONS, json=body)
    assert submitted.status_code == 202

    async def drain() -> None:
        while jobs.queue:
            owner, job_id = jobs.queue.pop(0)
            await run_job(
                jobs,
                HANDLERS,
                toolkit=toolkit,
                settings=ApiSettings(),
                owner=owner,
                job_id=job_id,
                predictions=predictions,
            )

    assert client.portal is not None
    client.portal.call(drain)
    found: Body = client.get(submitted.headers["Location"]).json()
    return found


async def _closes(toolkit: AsyncToolkit, symbol: str = "BARS.MC") -> pd.Series:
    series = await toolkit.series(symbol)
    close: pd.Series = series.adjusted_bars()["close"]
    return close


def _call(close: pd.Series, position: int, **changes: object) -> PredictionRecord:
    fields: dict[str, object] = {
        "symbol": "BARS.MC",
        "frequency": Frequency.DAY_1,
        "horizon": 1,
        "bar": pd.Timestamp(close.index[position]),
        "close": float(close.iloc[position]),
        "call": Call.UP,
        "probability": 0.6,
        "verdict": Verdict.WEAK,
        "promised": 0.55,
        "made_at": MADE,
        "prediction_set": PredictionSet(up=True, down=False),
        "alpha": 0.1,
        **changes,
    }
    return PredictionRecord(**fields)  # type: ignore[arg-type]


# ── A direction job keeps its call ──────────────────────────────────


def test_a_call_on_the_latest_bar_is_kept_and_its_resolution_scheduled(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
) -> None:
    job = _direct(client, jobs, toolkit, predictions, {"symbol": "BARS.MC", "horizon": 1})

    recorded = job["result"]["recorded"]
    assert recorded is not None
    record = client.get(PREDICTIONS).json()
    [call] = record["calls"]
    assert call["id"] == recorded
    assert (call["symbol"], call["horizon"], call["status"]) == ("BARS.MC", 1, "pending")
    assert call["bar"] == job["result"]["last"]
    assert call["call"] == job["result"]["call"]
    assert call["promised"] == job["result"]["assessment"]["hit_rate"]["accuracy"]
    assert (call["hit"], call["covered"], call["target"]) == (None, None, None)
    assert client.portal is not None
    [(stored, _)] = client.portal.call(predictions.history, OWNER)
    assert datetime.fromisoformat(call["due"]) == due(stored.record)
    first = next_attempt(stored.record, stored.record.made_at)
    assert predictions.scheduled == {(OWNER, first)}
    assert first >= due(stored.record) + RESOLVE_GRACE
    track = record["track_record"]
    assert (track["recorded"], track["pending"], track["resolved"]) == (1, 1, 0)
    assert (track["hits"], track["coverage"], track["drift"]) == (None, None, "insufficient")


def test_calling_the_same_bar_again_keeps_the_first_call(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
) -> None:
    body = {"symbol": "BARS.MC", "horizon": 1}
    first = _direct(client, jobs, toolkit, predictions, body)
    again = _direct(client, jobs, toolkit, predictions, body)

    assert again["result"]["recorded"] == first["result"]["recorded"]
    assert len(client.get(PREDICTIONS).json()["calls"]) == 1


def test_a_call_on_the_past_is_not_kept(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
) -> None:
    job = _direct(client, jobs, toolkit, predictions, {"symbol": "BARS.MC", "end": "2026-01-30"})

    assert job["status"] == "succeeded"
    assert job["result"]["recorded"] is None
    assert client.get(PREDICTIONS).json()["calls"] == []
    assert not predictions.scheduled


# ── The worker resolves them ────────────────────────────────────────


async def test_the_worker_resolves_what_has_closed_and_schedules_the_rest(
    toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    close = await _closes(toolkit)
    old, _ = await predictions.record(OWNER, _call(close, -10))
    latest, _ = await predictions.record(OWNER, _call(close, -1))
    now = MADE + timedelta(hours=1)

    settled = await resolve_pending(toolkit, predictions, OWNER, clock=lambda: now)

    again = next_attempt(latest.record, now)
    assert settled == Settled(resolved=1, pending=1, again=again)
    assert predictions.scheduled == {(OWNER, again)}
    history = dict(await predictions.history(OWNER))
    found = history[old]
    assert found == Resolution(
        Status.RESOLVED,
        target=pd.Timestamp(close.index[-9]),
        start=float(close.iloc[-10]),
        end=float(close.iloc[-9]),
    )
    assert history[latest] == Resolution(Status.PENDING)
    assert await predictions.pending(OWNER) == (latest,)


async def test_a_run_with_nothing_pending_does_nothing(
    toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    assert await resolve_pending(toolkit, predictions, OWNER) == Settled()
    assert not predictions.scheduled


async def test_a_source_that_is_down_is_not_an_outcome(
    toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    close = await _closes(toolkit)
    gone, _ = await predictions.record(OWNER, _call(close, -10, symbol="NOWHERE.MC"))

    settled = await resolve_pending(toolkit, predictions, OWNER, clock=lambda: MADE)

    assert (settled.resolved, settled.pending) == (0, 1)
    assert await predictions.pending(OWNER) == (gone,)
    assert predictions.scheduled == {(OWNER, next_attempt(gone.record, MADE))}


async def test_an_outcome_kept_meanwhile_by_another_run_stays_as_it_was(
    toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    close = await _closes(toolkit)
    stored, _ = await predictions.record(OWNER, _call(close, -10))
    calls = await predictions.pending(OWNER)
    await predictions.settle(OWNER, stored.id, Resolution(Status.LOST))

    async def stale(owner: str, *, limit: int = 500) -> tuple[Any, ...]:
        return calls  # what the other run had not yet kept when this one read

    predictions.pending = stale  # type: ignore[method-assign]
    settled = await resolve_pending(toolkit, predictions, OWNER)

    assert settled.resolved == 1
    assert dict(await predictions.history(OWNER))[stored] == Resolution(Status.LOST)


# ── The record over HTTP ────────────────────────────────────────────


async def _resolved_record(toolkit: AsyncToolkit, predictions: InMemoryPredictionStore) -> None:
    """Twelve daily calls up on BARS.MC that do not overlap, and one on another symbol."""
    close = await _closes(toolkit)
    for position in range(-40, -16, 2):
        await predictions.record(OWNER, _call(close, position))
    await predictions.record(OWNER, _call(close, -10, symbol="NOWHERE.MC"))
    await resolve_pending(toolkit, predictions, OWNER, clock=lambda: MADE)


def test_the_record_says_what_the_resolved_calls_are_worth(
    client: TestClient, toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    assert client.portal is not None
    client.portal.call(_resolved_record, toolkit, predictions)

    record = client.get(PREDICTIONS).json()

    calls = record["calls"]
    assert len(calls) == 13
    resolved = [call for call in calls if call["status"] == "resolved"]
    assert len(resolved) == 12
    for call in resolved:
        rose = call["end"] > call["start"]
        assert call["hit"] is rose
        assert call["covered"] is rose  # a set that holds only «up»
        assert call["change"] == pytest.approx(call["end"] / call["start"] - 1)
        assert call["due"] is None
    track = record["track_record"]
    assert (track["recorded"], track["resolved"], track["pending"]) == (13, 12, 1)
    hits = track["hits"]
    assert hits["trials"] == 12
    assert hits["successes"] == sum(call["hit"] for call in resolved)
    assert hits["expected"] == pytest.approx(0.55)
    assert hits["low"] <= hits["rate"] <= hits["high"]
    assert track["coverage"]["expected"] == pytest.approx(0.9)
    assert track["drift"] in {"ok", "watch", "drift"}
    assert [split["key"] for split in track["by_verdict"]] == ["weak"]
    assert [split["key"] for split in track["by_symbol"]] == ["BARS.MC"]
    assert sum(window["hits"]["trials"] for window in track["windows"]) == 12


def test_the_record_can_be_read_for_one_symbol(
    client: TestClient, toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    assert client.portal is not None
    client.portal.call(_resolved_record, toolkit, predictions)

    record = client.get(PREDICTIONS, params={"symbol": "NOWHERE.MC"}).json()

    assert [call["symbol"] for call in record["calls"]] == ["NOWHERE.MC"]
    assert record["track_record"]["hits"] is None
    assert client.get(PREDICTIONS, params={"symbol": ""}).status_code == 422


def test_a_pending_call_says_when_it_is_due(
    client: TestClient, toolkit: AsyncToolkit, predictions: InMemoryPredictionStore
) -> None:
    async def keep() -> PredictionRecord:
        close = await _closes(toolkit)
        record = _call(close, -1)
        await predictions.record(OWNER, record)
        return record

    assert client.portal is not None
    record = client.portal.call(keep)

    [call] = client.get(PREDICTIONS).json()["calls"]
    assert datetime.fromisoformat(call["due"]) == due(record)


def test_without_a_database_there_is_no_record(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        response = c.get(PREDICTIONS)

    assert response.status_code == 503
    assert response.json()["type"].endswith("#persistence-not-configured")
