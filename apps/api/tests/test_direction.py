"""The direction model over HTTP, in the background, on SYNTHETIC series (ADR-0069)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from investinglab.analytics.direction import FEATURES
from investinglab.domain.predictions import Status
from investinglab_api.jobs import HANDLERS, run_job
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository, InMemoryPredictionStore

    type Body = dict[str, Any]

DIRECTIONS = "/api/v1/jobs/directions"


def _run(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    body: Body,
    predictions: InMemoryPredictionStore | None = None,
) -> Body:
    """Submit a direction job, run it as a worker would and read it back."""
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


def test_the_direction_model_is_trained_and_judged_in_the_background(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    job = _run(client, jobs, toolkit, {"symbol": "BARS.MC", "horizon": 1})

    assert (job["kind"], job["status"], job["progress"]) == ("direction", "succeeded", 1.0)
    assert job["parameters"] == {
        "symbol": "BARS.MC",
        "start": None,
        "end": None,
        "frequency": "1d",
        "horizon": 1,
        "alpha": 0.1,
        "seed": 42,
    }
    result = job["result"]
    assert (result["symbol"], result["horizon"], result["bars"]) == ("BARS.MC", 1, 600)
    assert result["refusal"] is None
    assert result["features"] == list(FEATURES[:-1])  # no volume, no volume feature
    assert (result["adjusted"], result["volume"]) == (False, False)
    assert result["call"] in {"up", "down", "both", "neither", "neutral"}
    assert 0 <= result["probability"] <= 1
    assessment = result["assessment"]
    assert assessment["verdict"] in {"edge", "weak", "no_edge"}
    hits = assessment["hit_rate"]
    assert hits["low"] <= hits["accuracy"] <= hits["high"]
    assert hits["baseline"] == pytest.approx(max(hits["up_rate"], 1 - hits["up_rate"]))
    persistence = assessment["persistence"]
    assert persistence["model_only"] + persistence["persistence_only"] <= hits["observations"]
    assert 0 <= persistence["p_value"] <= 1
    conformal = assessment["conformal"]
    assert conformal["alpha"] == pytest.approx(0.1)
    assert 0 < conformal["min_probability"] <= 1
    assert conformal["calibration"] + conformal["holdout"]["observations"] <= hits["observations"]
    walk = result["walk_forward"]
    assert len(walk["folds"]) == walk["usable"] <= walk["splits"]
    assert walk["gap"] >= 1  # the label of a training row reaches a bar ahead
    assert len(result["drivers"]) <= 6
    assert all(group["features"] for group in result["importance"])


def test_too_few_bars_is_a_refusal_not_a_failure(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    job = _run(client, jobs, toolkit, {"symbol": "BARS.MC", "start": "2025-04-01"})

    assert job["status"] == "succeeded"
    result = job["result"]
    assert result["refusal"] == "few_bars"
    assert result["bars"] < 100
    assert (result["call"], result["assessment"], result["walk_forward"]) == (None, None, None)


def test_bars_without_highs_and_lows_fail_the_job(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    job = _run(client, jobs, toolkit, {"symbol": "AAA.MC"})

    assert job["status"] == "failed"
    assert job["error"]["type"].endswith("invalid-request")
    assert "no highs" in job["error"]["detail"]


@pytest.mark.parametrize(
    "body",
    [
        {"symbol": "BARS.MC", "horizon": 0},
        {"symbol": "BARS.MC", "horizon": 61},
        {"symbol": "BARS.MC", "alpha": 0.6},
        {"symbol": "BARS.MC", "alpha": 0},
        {"symbol": "BARS.MC", "seed": -1},
        {"symbol": ""},
        {"symbol": "BARS.MC", "model": "forest"},
    ],
)
def test_a_direction_request_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository, body: Body
) -> None:
    assert client.post(DIRECTIONS, json=body).status_code == 422
    assert not jobs.queue


def test_its_call_on_the_latest_bar_is_kept_once_to_be_resolved_when_due(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
) -> None:
    body = {"symbol": "BARS.MC", "horizon": 1}

    first = _run(client, jobs, toolkit, body, predictions)["result"]
    again = _run(client, jobs, toolkit, body, predictions)["result"]

    kept = first["kept"]
    assert kept["new"]
    assert kept["due"] == "2025-04-20T00:00:00Z"  # Friday 18th, a day on at least, its day over
    assert again["kept"] == {**kept, "new": False}  # the same bar: the first call stays
    [(stored, resolution)] = client.portal.call(predictions.history, "local")  # type: ignore[union-attr]
    assert str(stored.id) == kept["id"]
    assert (stored.record.symbol, stored.record.horizon) == ("BARS.MC", 1)
    assert resolution.status is Status.PENDING
    [listed] = client.get("/api/v1/predictions").json()["calls"]  # what the owner reads back
    assert (listed["id"], listed["due"]) == (kept["id"], kept["due"])
    assert listed["outcome"]["status"] == "pending"


def test_a_call_on_the_past_is_not_kept(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    predictions: InMemoryPredictionStore,
) -> None:
    job = _run(client, jobs, toolkit, {"symbol": "BARS.MC", "end": "2025-01-31"}, predictions)

    assert job["result"]["kept"] is None
    assert client.portal.call(predictions.history, "local") == ()  # type: ignore[union-attr]
