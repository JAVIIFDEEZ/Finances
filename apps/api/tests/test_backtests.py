"""Backtests over HTTP on SYNTHETIC series: in the request, in the background, and refused.

Also what runs many of them: a strategy's robustness and the Laboratory.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, NoReturn

import pytest

from investinglab.analytics.search import CLASSICS, Generation
from investinglab.analytics.validation import CALIBRATED
from investinglab.domain import COST_PROFILES
from investinglab.domain.laboratory import Confirmation
from investinglab.domain.strategy import PermutationTest
from investinglab_api import use_cases
from investinglab_api.jobs import HANDLERS, JobCancelledError, JobContext, Progress, run_job
from investinglab_api.mappers import laboratory_out
from investinglab_api.schemas.backtest import CLASSIC_NAMES
from investinglab_api.schemas.robustness import VerdictOut
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi.testclient import TestClient

    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository

    type Body = dict[str, Any]

BACKTESTS = "/api/v1/backtests"


def work(client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit) -> None:
    """Run every queued job, as a worker would."""

    async def drain() -> None:
        while jobs.queue:
            owner, job_id = jobs.queue.pop(0)
            await run_job(
                jobs, HANDLERS, toolkit=toolkit, settings=ApiSettings(), owner=owner, job_id=job_id
            )

    assert client.portal is not None
    client.portal.call(drain)


def _slope(op: str) -> Body:
    return {"type": "slope", "indicator": "PRICE", "op": op, "bars": 1}


SWING: Body = {
    "entry": {"conditions": [_slope("rising")]},
    "exit": {"conditions": [_slope("falling")]},
    "risk": {"stop_loss_pct": 0.05},
}


def test_a_classic_strategy_with_its_markets_costs(client: TestClient) -> None:
    response = client.post(
        BACKTESTS, json={"symbol": "BARS.MC", "strategy": "sma_crossover", "start": "2024-06-03"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "BARS.MC"
    assert body["start"] == "2024-06-03"  # it trades from the start...
    assert body["ready_at"] < "2024-06-03"  # ...with its averages warmed up before it
    assert body["definition_hash"] == CLASSICS["sma_crossover"].definition_hash
    market = body["market"]
    assert market["profile"]["key"] == "XMAD"
    assert market["profile"]["tax"] == "ITF"
    assert "commission_bps" in market["profile"]["assumed"]
    assert market["tax_presumed"] is True
    assert body["costs"]["tax"] > 0
    assert len(body["equity"]) > 100
    assert body["equity"][-1]["value"] == pytest.approx(body["final_equity"])
    assert body["statistics"]["count"] == len(body["trades"])
    assert body["metrics"]["periods_per_year"] == 252
    significance = body["significance"]
    assert significance["low"] <= significance["sharpe"] <= significance["high"]
    assert 0 <= significance["psr"] <= 1
    assert significance["bars"] == len(body["equity"])


def test_a_strategy_as_data_with_your_brokers_fees(client: TestClient) -> None:
    response = client.post(
        BACKTESTS,
        json={
            "symbol": "BARS.MC",
            "strategy": SWING,
            "commission_bps": 2,
            "taxable": False,
            "initial_capital": 50_000,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["strategy"]["risk"]["stop_loss_pct"] == 0.05
    assert body["market"]["commission_bps"] == 2
    assert body["costs"]["tax"] == 0
    assert body["initial_capital"] == 50_000
    assert {trade["exit_reason"] for trade in body["trades"]} <= {
        "signal",
        "stop_loss",
        "end_of_data",
    }


@pytest.mark.parametrize(
    ("strategy", "detail"),
    [
        ({**SWING, "risk": {"stop_loss_pct": 5.0}}, "stop_loss_pct must be between 0 and 1"),
        (
            {**SWING, "exit": {"conditions": [{**_slope("rising"), "indicator": "NOPE"}]}},
            "exit.conditions[0]: unknown indicator",
        ),
        ({**SWING, "direction": "both"}, "needs short_entry and short_exit"),
    ],
)
def test_an_invalid_strategy_is_a_problem_saying_where(
    client: TestClient, strategy: Body, detail: str
) -> None:
    response = client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": strategy})

    assert response.status_code == 422
    assert detail in response.json()["detail"]


def test_what_the_schema_refuses(client: TestClient) -> None:
    unknown = client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": "nope"})
    cross = {"type": "cross", "a": {"indicator": "PRICE"}, "b": {"indicator": "SMA"}}
    negated = client.post(
        BACKTESTS,
        json={
            "symbol": "BARS.MC",
            "strategy": {
                **SWING,
                "entry": {"conditions": [{**cross, "op": "cross_above", "negate": True}]},
            },
        },
    )

    assert unknown.status_code == 422
    assert negated.status_code == 422  # a cross has no negation


def test_a_strategy_is_checked_as_what_it_was_sent_as(client: TestClient) -> None:
    def problems(strategy: object) -> list[tuple[list[str], str]]:
        body = client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": strategy}).json()
        return [(error["location"], error["type"]) for error in body["errors"]]

    # Sent as data, it is not also compared with the classics' names; as a name, the reverse.
    assert problems({"entry": SWING["entry"]}) == [
        (["body", "strategy", "definition", "exit"], "missing")
    ]
    assert problems("nope") == [(["body", "strategy", "classic"], "literal_error")]


def test_a_market_that_cannot_be_traded_so(client: TestClient) -> None:
    short = {**SWING, "direction": "short"}

    response = client.post(
        BACKTESTS, json={"symbol": "BARS.MC", "strategy": short, "profile": "binance-spot"}
    )
    unknown = client.post(
        BACKTESTS, json={"symbol": "BARS.MC", "strategy": SWING, "profile": "NOPE"}
    )

    assert response.status_code == 422
    assert "cannot be sold short" in response.json()["detail"]
    assert unknown.status_code == 422
    assert "Unknown cost profile" in unknown.json()["detail"]


def test_the_classics_and_the_cost_profiles_are_listed(client: TestClient) -> None:
    classics = client.get("/api/v1/strategies/classics").json()
    profiles = client.get("/api/v1/cost-profiles").json()

    assert [c["name"] for c in classics] == list(CLASSICS) == list(CLASSIC_NAMES)
    assert classics[0]["definition_hash"] == CLASSICS["rsi_reversal"].definition_hash
    assert {p["key"] for p in profiles} == set(COST_PROFILES)
    paris = next(p for p in profiles if p["key"] == "XPAR")
    assert (paris["tax"], paris["tax_bps"]) == ("TTF", 40.0)
    assert next(p for p in profiles if p["key"] == "binance-usdm")["product"] == "perpetual"


def test_a_backtest_in_the_background_gives_what_the_request_gives(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    body = {"symbol": "BARS.MC", "strategy": "rsi_reversal", "start": "2024-06-03"}

    submitted = client.post("/api/v1/jobs/backtests", json=body)
    work(client, jobs, toolkit)
    read = client.get(submitted.headers["Location"])
    direct = client.post(BACKTESTS, json=body).json()

    assert submitted.status_code == 202
    assert submitted.json()["kind"] == "backtest"
    job = read.json()
    assert (job["kind"], job["status"], job["progress"]) == ("backtest", "succeeded", 1.0)
    assert job["parameters"]["strategy"] == "rsi_reversal"
    assert job["result"] == direct


def test_a_background_backtest_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    wrong = {"symbol": "BARS.MC", "strategy": {**SWING, "risk": {"max_bars": 0}}}
    unknown = {"symbol": "BARS.MC", "strategy": SWING, "profile": "NOPE"}

    assert client.post("/api/v1/jobs/backtests", json=wrong).status_code == 422
    assert client.post("/api/v1/jobs/backtests", json=unknown).status_code == 422
    assert not jobs.queue


# ── A strategy's robustness, in the background (ADR-0055) ─────────────

ROBUSTNESS = "/api/v1/jobs/robustness"


def test_a_strategys_robustness_runs_every_control_on_the_same_backtest(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    backtest = {"symbol": "BARS.MC", "strategy": SWING, "start": "2024-06-03"}

    submitted = client.post(ROBUSTNESS, json={**backtest, "preset": "fast"})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()
    direct = client.post(BACKTESTS, json=backtest).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("robustness", "succeeded", 1.0)
    assert job["parameters"]["preset"] == "fast"
    result = job["result"]
    assert result["backtest"] == direct  # the same backtest, then its controls
    assert result["budget"] == {
        "preset": "fast",
        "neighbours": 8,
        "permutations": 40,
        "simulations": 300,
        "splits": 3,
        "seed": 42,
    }
    verdict = result["verdict"]
    assert 0 <= verdict["score"] <= 100
    assert verdict["verdict"] in {"robust", "fragile", "overfit"}
    assert set(verdict["components"]) <= {"pbo", "dsr", "walk_forward", "bootstrap", "permutation"}
    assert verdict["policy"] == "calibrated"  # the weights and thresholds that judged it
    assert sum(verdict["weights"].values()) == pytest.approx(1)
    assert (verdict["robust_from"], verdict["fragile_from"]) == (
        CALIBRATED.robust_from,
        CALIBRATED.fragile_from,
    )
    assert result["trials"] == "neighbours"
    assert result["overfitting"]["configurations"] == 8
    assert result["bias"]["leaky"] is False
    assert {d["indicator"] for d in result["bias"]["drift"]} == {"PRICE"}
    assert direct["trades"]  # it trades, so its shuffles are tested
    deflated = result["deflated"]
    curve = deflated["curve"]
    assert (curve[0]["trials"], curve[0]["sharpe"]) == (1, 0.0)  # one trial: no luck to explain
    assert curve[-1]["trials"] == deflated["trials"]
    assert curve[-1]["sharpe"] == pytest.approx(deflated["annualised_threshold"])
    assert [p["sharpe"] for p in curve] == sorted(p["sharpe"] for p in curve)
    scale = deflated["annualised_sharpe"] / deflated["sharpe"]
    assert deflated["annualised_threshold"] == pytest.approx(deflated["threshold"] * scale)
    permutation = result["permutation"]
    assert permutation["permutations"] == 40
    assert len(permutation["null"]) == 40 - permutation["untraded"]
    assert permutation["null"] == sorted(permutation["null"])
    beaten = sum(ratio >= permutation["observed"] for ratio in permutation["null"])
    beaten += permutation["untraded"] if permutation["observed"] <= 0 else 0
    assert permutation["percentile"] == pytest.approx(1 - beaten / 40)
    assert all("test_start" in fold for fold in result["walk_forward"]["folds"])


def test_a_verdict_stored_before_the_calibration_reads_as_cryptoworlds() -> None:
    stored = {
        "score": 66,
        "verdict": "fragile",
        "weaknesses": [],
        "strengths": [],
        "components": {},
    }

    found = VerdictOut.model_validate(stored)

    assert found.policy == "cryptoworld"
    assert (found.robust_from, found.fragile_from) == (70, 45)
    assert found.weights["pbo"] == pytest.approx(0.3)


def test_a_strategys_robustness_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    wrong = {"symbol": "BARS.MC", "strategy": {**SWING, "risk": {"max_bars": 0}}}
    unknown = {"symbol": "BARS.MC", "strategy": SWING, "profile": "NOPE"}
    preset = {"symbol": "BARS.MC", "strategy": SWING, "preset": "quick"}

    assert client.post(ROBUSTNESS, json=wrong).status_code == 422
    assert client.post(ROBUSTNESS, json=unknown).status_code == 422
    assert client.post(ROBUSTNESS, json=preset).status_code == 422
    assert not jobs.queue


def test_robustness_jobs_are_listed_with_the_rest(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    client.post(ROBUSTNESS, json={"symbol": "BARS.MC", "strategy": "ema_trend"})

    listed = client.get("/api/v1/jobs").json()["items"]

    assert [job["kind"] for job in listed] == ["robustness"]
    assert jobs.queue


# ── The Laboratory, in the background (ADR-0060, ADR-0061) ───────────

LABORATORY = "/api/v1/jobs/laboratory"


def test_the_laboratory_searches_gates_and_tests_the_holdout(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    submitted = client.post(LABORATORY, json={"symbol": "BARS.MC", "preset": "fast"})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("laboratory", "succeeded", 1.0)
    result = job["result"]
    assert result["settings"] == {
        "preset": "fast",
        "direction": "long",
        "seed": 42,
        "population": 24,
        "generations": 8,
        "islands": 1,
        "restarts": 1,
        "attempts": 6,
        "finalists": 3,
        "holdout": 0.2,
        "holdout_level": 0.01,
        "holdout_permutations": 199,
        "permutations": 40,
        "splits": 3,
        "trials": 300,
    }
    assert result["rounds"] == 1
    assert [(g["round"], g["index"]) for g in result["generations"]] == [(0, i) for i in range(8)]
    scored = result["generations"][-1]["evaluations"]  # one round: everything it scored
    assert result["tried"] + result["refused"] == scored
    assert 0 < result["sampled"] <= min(result["tried"], 300)
    candidates = result["candidates"]
    assert 0 < len(candidates) <= 6
    for candidate in candidates:
        robust = candidate["verdict"]["verdict"] == "robust"
        assert candidate["searched"]["end"] < result["holdout_start"]
        assert candidate["holdout"]["start"] >= result["holdout_start"]
        assert candidate["permutation"]["permutations"] == 40
        deflated = candidate["deflated"]  # deflated by every trial of its round, refused ones too
        assert deflated["trials"] <= result["tried"] + result["refused"]
        assert deflated["curve"][-1]["trials"] == deflated["trials"]
        assert candidate["fitness"]["value"] is not None  # the gate only tests scored ones
        assert (candidate["confirmation"] is not None) == robust
        assert (candidate["standing"] == "rejected") == (not robust)


async def test_the_laboratory_maps_what_the_holdout_confirmed(toolkit: AsyncToolkit) -> None:
    found = await toolkit.laboratory("BARS.MC", preset="fast")
    first = found.gated[0]
    test = PermutationTest(observed=2.5, permuted=(0.4, 0.1), untraded=197, p_value=0.005, rivals=2)
    confirmed = replace(found, gated=(replace(first, confirmation=Confirmation(test, 0.01)),))

    candidate = laboratory_out(confirmed, "fast").candidates[0]

    assert candidate.confirmation is not None
    assert candidate.confirmation.model_dump() == {
        "observed": 2.5,
        "p_value": 0.005,
        "level": 0.01,
        "percentile": 1.0,
        "permutations": 199,
        "untraded": 197,
        "rivals": 2,
        "null": [0.1, 0.4],
    }
    assert candidate.standing == first.standing.value  # the standing is the core's


def test_the_laboratory_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    refused = [
        {"symbol": "BARS.MC", "profile": "NOPE"},
        {"symbol": "BARS.MC", "preset": "quick"},
        {"symbol": "BARS.MC", "direction": "sideways"},
        {"symbol": "BARS.MC", "seed": -1},
        {"symbol": "BARS.MC", "strategy": "ema_trend"},  # it searches for them
    ]

    assert [client.post(LABORATORY, json=body).status_code for body in refused] == [422] * 5
    assert not jobs.queue


def test_a_short_search_where_nothing_can_be_shorted_fails_with_why(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    body = {"symbol": "BARS.MC", "profile": "binance-spot", "direction": "short"}

    submitted = client.post(LABORATORY, json=body)
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()

    assert job["status"] == "failed"
    assert job["error"]["type"].endswith("invalid-request")
    assert "cannot be sold short" in job["error"]["detail"]


def _generation(index: int) -> Generation:
    return Generation(
        index=index,
        best=1.0,
        mean=0.5,
        diversity=10,
        island_best=(1.0,),
        mutation_rate=0.35,
        stagnation=0,
        hypermutation=False,
        top=(),
        evaluations=10 * (index + 1),
    )


class _StopError(Exception):
    """Ends a search the test stands in for."""


async def test_the_laboratory_reports_each_generation_and_can_be_cancelled(
    toolkit: AsyncToolkit, monkeypatch: pytest.MonkeyPatch
) -> None:
    progress = Progress()
    reported: list[tuple[float | None, str | None]] = []

    async def search(
        _toolkit: object,
        _request: object,
        on_generation: Callable[[int, Generation], None],
    ) -> NoReturn:
        for round_ in range(2):  # balanced: two rounds of 15 generations
            for index in range(15):
                on_generation(round_, _generation(index))
                reported.append(progress.snapshot())
        progress.cancelled.set()
        on_generation(1, _generation(0))  # the owner asked to stop: the next report raises
        raise _StopError

    monkeypatch.setattr(use_cases, "laboratory", search)
    context = JobContext(
        parameters={"symbol": "BARS.MC", "preset": "balanced"},
        toolkit=toolkit,
        settings=ApiSettings(),
        progress=progress,
    )

    with pytest.raises(JobCancelledError):
        await HANDLERS["laboratory"](context)

    fractions = [fraction for fraction, _ in reported]
    stages = [stage for _, stage in reported]
    expected = [(round_ + 0.5 * (index + 1) / 15) / 2 for round_ in (0, 1) for index in range(15)]
    assert fractions == pytest.approx(expected)  # the second round ends at 0.75: its gate
    assert stages == (["searching"] * 14 + ["testing"]) * 2  # each round's gate comes next
