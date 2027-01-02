"""Backtests over HTTP on SYNTHETIC series: in the request, in the background, and refused."""

from __future__ import annotations

import itertools
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest

from investinglab import toolkit as toolkit_module
from investinglab.analytics.metamodel import MetaEvaluation
from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search import CLASSICS, LIBRARY, STRATEGIES, GeneticConfig
from investinglab.analytics.technical import CATALOGUE
from investinglab.analytics.validation import CALIBRATED, NearMiss, Obstacle
from investinglab.domain import COST_PROFILES
from investinglab.domain.laboratory import Finalist, LaboratoryConfig
from investinglab.domain.robustness import RobustnessBudget
from investinglab_api.jobs import CONVICTION as CONVICTION_KIND
from investinglab_api.jobs import HANDLERS, JobContext, Progress, run_job
from investinglab_api.jobs import PARAMETER_SPACE as PARAMETER_SPACE_KIND
from investinglab_api.jobs import RETESTS as RETESTS_KIND
from investinglab_api.mappers import parameter_space_out
from investinglab_api.schemas.backtest import CLASSIC_NAMES, STRATEGY_NAMES, BacktestOut
from investinglab_api.schemas.conviction import MAX_HORIZON, MAX_MULTIPLE
from investinglab_api.schemas.parameter_space import MAX_GRID_COMBOS, MAX_GRID_POINTS
from investinglab_api.schemas.retests import MAX_NOISE_RUNS
from investinglab_api.schemas.robustness import VerdictOut
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from investinglab.ports import JsonValue
    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository, InMemorySearchRegistry

    type Body = dict[str, Any]

BACKTESTS = "/api/v1/backtests"


def work(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    searches: InMemorySearchRegistry | None = None,
) -> None:
    """Run every queued job, as a worker would (recording Laboratory searches, if given)."""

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
                searches=searches,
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


def test_a_backtest_is_measured_against_holding_its_instrument(client: TestClient) -> None:
    body = client.post(
        BACKTESTS, json={"symbol": "BARS.MC", "strategy": "sma_crossover", "start": "2024-06-03"}
    ).json()

    relative = body["relative"]
    assert relative["bars"] == len(body["equity"]) - 1  # from the second bar
    assert relative["lags"] >= 1
    assert 0 <= relative["alpha_p"] <= 1
    assert -1 <= relative["correlation"] <= 1
    assert relative["r_squared"] == pytest.approx(relative["correlation"] ** 2)
    assert relative["tracking_error"] > 0
    assert relative["information_ratio"] == pytest.approx(
        relative["active_return"] / relative["tracking_error"]
    )
    years = body["years"]
    assert [year["year"] for year in years] == sorted({int(p["time"][:4]) for p in body["equity"]})
    assert sum(year["bars"] for year in years) == len(body["equity"]) - 1
    assert years[0]["partial"] is True  # it starts in June
    for year in years:
        assert year["difference"] == pytest.approx(year["strategy"] - year["held"])
    compounded = 1.0
    for year in years:
        compounded *= 1 + year["held"]
    assert compounded - 1 == pytest.approx(body["buy_and_hold"])
    drawdowns = body["drawdowns"]
    assert 1 <= len(drawdowns) <= 5
    assert drawdowns[0]["depth"] == pytest.approx(body["metrics"]["max_drawdown"], rel=1e-9)
    assert all(a["depth"] <= b["depth"] for a, b in itertools.pairwise(drawdowns))


def test_a_backtest_stored_before_the_comparison_still_reads(client: TestClient) -> None:
    body = client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": "sma_crossover"}).json()

    stored = BacktestOut.model_validate(
        {key: value for key, value in body.items() if key not in {"relative", "years", "drawdowns"}}
    )

    assert (stored.relative, stored.years, stored.drawdowns) == (None, [], [])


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


def test_every_strategy_with_a_name_is_listed_with_its_origin(client: TestClient) -> None:
    listed = client.get("/api/v1/strategies").json()

    assert [s["name"] for s in listed] == list(STRATEGIES) == list(STRATEGY_NAMES)
    assert [s["name"] for s in listed if s["classic"]] == list(CLASSICS)
    connors = next(s for s in listed if s["name"] == "connors_rsi2")
    assert connors["family"] == "mean_reversion"
    assert "Connors" in connors["origin"]
    assert connors["definition_hash"] == LIBRARY["connors_rsi2"].spec.definition_hash
    assert next(s for s in listed if s["name"] == "four_week_rule")["direction"] == "both"
    assert next(s for s in listed if s["name"] == "double_seven")["approximation"]


def test_a_published_rule_is_backtested_by_its_name(client: TestClient) -> None:
    response = client.post(
        BACKTESTS, json={"symbol": "BARS.MC", "strategy": "connors_rsi2", "start": "2024-06-03"}
    )

    assert response.status_code == 200
    assert response.json()["definition_hash"] == LIBRARY["connors_rsi2"].spec.definition_hash
    unknown = client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": "nope"})
    assert unknown.status_code == 422


def test_the_grammar_lists_what_a_strategy_can_say(client: TestClient) -> None:
    grammar = client.get("/api/v1/strategies/grammar").json()

    assert [i["name"] for i in grammar["indicators"]] == list(CATALOGUE)
    assert [p["name"] for p in grammar["patterns"]] == list(PATTERNS)
    rsi = next(i for i in grammar["indicators"] if i["name"] == "RSI")
    assert rsi["kind"] == "oscillator"
    assert rsi["threshold"] == [15.0, 85.0]
    assert rsi["parameters"] == [
        {"name": "window", "default": 14.0, "low": 7.0, "high": 21.0, "integer": True}
    ]
    sma = next(i for i in grammar["indicators"] if i["name"] == "SMA")
    assert (sma["kind"], sma["threshold"], sma["columns"]) == ("level", None, ["close"])
    orb = next(p for p in grammar["patterns"] if p["name"] == "ORB_UP")
    assert orb["intraday"] is True
    assert next(p for p in grammar["patterns"] if p["name"] == "MORNING_STAR")["generated"] is False
    assert grammar["max_conditions"] == 3


def test_a_strategy_is_checked_without_a_backtest(client: TestClient) -> None:
    checked = client.post("/api/v1/strategies/check", json=SWING)
    refused = client.post(
        "/api/v1/strategies/check",
        json={
            "entry": {"conditions": [{"type": "threshold", "indicator": "SMA", "op": "gt",
                                      "threshold": 3}]},
            "exit": {"conditions": [_slope("falling")]},
        },
    )  # fmt: skip

    assert checked.status_code == 200
    body = checked.json()
    assert len(body["definition_hash"]) == 12
    assert body["indicators"] == ["PRICE"]
    assert body["strategy"]["risk"]["stop_loss_pct"] == 0.05
    assert refused.status_code == 422
    assert "entry.conditions[0]" in refused.json()["detail"]
    assert "level in price units" in refused.json()["detail"]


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
    permutation = result["permutation"]
    assert permutation["permutations"] == 40
    null = permutation["null"]  # the best Sharpe ratio of each shuffle that traded, ascending
    assert len(null) == 40 - permutation["untraded"]
    assert null == sorted(null)
    assert permutation["rivals"] == 0  # one strategy, tested alone
    assert 0 <= permutation["percentile"] <= 1
    assert permutation["p_value"] == pytest.approx((40 * (1 - permutation["percentile"]) + 1) / 41)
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


# ── A strategy's retest cascade, in the background (ADR-0063) ─────────

RETESTS = "/api/v1/jobs/retests"


def test_a_strategys_retests_run_on_the_same_backtest_and_say_what_they_found(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    backtest = {"symbol": "BARS.MC", "strategy": SWING, "start": "2024-06-03"}

    submitted = client.post(RETESTS, json={**backtest, "noise_runs": 3})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()
    direct = client.post(BACKTESTS, json=backtest).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("retests", "succeeded", 1.0)
    assert (job["parameters"]["noise_runs"], job["parameters"]["seed"]) == (3, 42)
    result = job["result"]
    assert result["backtest"] == direct  # the same backtest, then its retests
    checks = {check["retest"]: check["passed"] for check in result["checks"]}
    assert list(checks) == [
        "noise",
        "starting_bar",
        "skipped_trades",
        "parameter_sensitivity",
        "temporal_stability",
    ]
    noise, starts, skipped = result["noise"], result["starting_bar"], result["skipped"]
    sensitivity, stability = result["sensitivity"], result["stability"]
    assert len(noise["sharpes"]) == 3
    assert (noise["threshold"], noise["fraction"]) == (0.6, 0.25)
    assert checks["noise"] == (noise["positive"] >= noise["threshold"])
    assert [start["offset"] for start in starts["starts"]] == [0, 5, 11, 23, 37]
    assert starts["starts"][0]["sharpe"] == pytest.approx(noise["observed"])  # 0: as it was
    assert checks["starting_bar"] == (starts["positive"] >= starts["threshold"])
    assert skipped["trades"] == len(direct["trades"])
    assert (skipped["kept"], skipped["runs"]) == (round(skipped["trades"] * 0.9), 200)
    assert checks["skipped_trades"] == (skipped["profitable"] >= skipped["threshold"])
    assert (len(sensitivity["sharpes"]), sensitivity["threshold"]) == (11, 0.5)
    assert checks["parameter_sensitivity"] == (sensitivity["positive"] >= 0.5)
    assert len(stability["profits"]) == 10
    assert checks["temporal_stability"] == stability["stable"]
    found = set(checks.values())  # failed one, could not measure one, or passed them all
    assert result["survived"] is (False if False in found else None if None in found else True)
    regimes = result["regimes"]
    assert regimes["calm_below"] < regimes["turbulent_above"]
    assert {part["regime"] for part in regimes["by_regime"]} <= {"calm", "normal", "turbulent"}
    assert sum(part["share"] for part in regimes["by_regime"]) == pytest.approx(1)


def test_a_retest_cascade_reports_its_backtests_as_each_retest_starts(
    client: TestClient, toolkit: AsyncToolkit
) -> None:
    class Recorded(Progress):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float | None, str | None]] = []

        def update(self, fraction: float | None = None, stage: str | None = None) -> None:
            super().update(fraction, stage)
            self.seen.append(self.snapshot())

    progress = Recorded()
    parameters: dict[str, JsonValue] = {
        "symbol": "BARS.MC",
        "strategy": SWING,
        "start": "2024-06-03",
        "noise_runs": 3,
    }
    context = JobContext(
        parameters=parameters, toolkit=toolkit, settings=ApiSettings(), progress=progress, owner="o"
    )

    assert client.portal is not None
    client.portal.call(HANDLERS[RETESTS_KIND], context)

    backtests = 1 + 3 + 5 + 11  # its own, with noise, from later starts and its neighbours
    assert progress.seen == [
        (0.0, "testing"),
        (1 / backtests, "testing"),
        (4 / backtests, "testing"),
        (9 / backtests, "testing"),
        (1.0, "summarising"),
    ]


def test_a_strategys_retests_are_checked_before_they_are_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    wrong = {"symbol": "BARS.MC", "strategy": {**SWING, "risk": {"max_bars": 0}}}
    unknown = {"symbol": "BARS.MC", "strategy": SWING, "profile": "NOPE"}
    none = {"symbol": "BARS.MC", "strategy": SWING, "noise_runs": 0}
    too_many = {"symbol": "BARS.MC", "strategy": SWING, "noise_runs": MAX_NOISE_RUNS + 1}

    for body in (wrong, unknown, none, too_many):
        assert client.post(RETESTS, json=body).status_code == 422
    assert not jobs.queue


# ── The parameter space: SPP (ADR-0064) ─────────────────────────────

PARAMETER_SPACE = "/api/v1/jobs/parameter-space"


def test_a_strategys_parameter_space_sets_its_median_against_the_best_and_its_own(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    backtest = {"symbol": "BARS.MC", "strategy": SWING, "start": "2024-06-03"}
    grid = {"points": 2, "max_combos": 6, "seed": 3}

    submitted = client.post(PARAMETER_SPACE, json={**backtest, **grid})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()
    direct = client.post(BACKTESTS, json=backtest).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("parameter_space", "succeeded", 1.0)
    assert {name: job["parameters"][name] for name in grid} == grid
    result = job["result"]
    assert result["definition_hash"] == direct["definition_hash"]
    assert result["observed"] == pytest.approx(direct["significance"]["sharpe"])
    axes, combos = result["axes"], result["combos"]
    assert axes
    assert [axis["name"] for axis in axes][-1] == "risk.stop_loss_pct"
    for axis in axes:
        assert axis["values"] == sorted(axis["values"])
        assert axis["low"] <= axis["values"][0] <= axis["values"][-1] <= axis["high"]
    assert result["truncated"] is (result["size"] > 6)
    assert len(combos) + result["refused"] == min(result["size"], 6)
    assert all(len(combo["values"]) == len(axes) for combo in combos)
    sharpes = [combo["sharpe"] for combo in combos]
    assert result["untraded"] == sharpes.count(None)
    spread = result["spread"]
    measured = [sharpe for sharpe in sharpes if sharpe is not None]
    assert spread is not None
    assert spread["p5"] <= spread["p25"] <= spread["median"] <= spread["best"] == max(measured)
    assert spread["gap"] == pytest.approx(spread["best"] - spread["median"])
    best = next(combo for combo in combos if combo["sharpe"] == spread["best"])
    assert [axis["best"] for axis in axes] == best["values"]
    assert result["observed_gap"] == pytest.approx(result["observed"] - spread["median"])
    below = sum(sharpe < result["observed"] for sharpe in measured) / len(measured)
    assert result["observed_percentile"] == pytest.approx(below)


def test_a_parameter_space_reports_the_share_of_its_combinations_backtested(
    client: TestClient, toolkit: AsyncToolkit
) -> None:
    class Recorded(Progress):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float | None, str | None]] = []

        def update(self, fraction: float | None = None, stage: str | None = None) -> None:
            super().update(fraction, stage)
            self.seen.append(self.snapshot())

    progress = Recorded()
    parameters: dict[str, JsonValue] = {
        "symbol": "BARS.MC",
        "strategy": SWING,
        "start": "2024-06-03",
        "points": 2,
        "max_combos": 3,
    }
    context = JobContext(
        parameters=parameters, toolkit=toolkit, settings=ApiSettings(), progress=progress, owner="o"
    )

    assert client.portal is not None
    client.portal.call(HANDLERS[PARAMETER_SPACE_KIND], context)

    assert progress.seen == [
        (0.0, "backtesting"),
        (pytest.approx(1 / 3), "backtesting"),
        (pytest.approx(2 / 3), "backtesting"),
        (1.0, "backtesting"),
        (1.0, "summarising"),
    ]


def test_a_strategy_without_a_number_to_move_has_an_empty_space() -> None:
    found = parameter_space_out(None, "sma_crossover")

    assert found.definition_hash == CLASSICS["sma_crossover"].definition_hash
    assert (found.axes, found.combos, found.size, found.spread) == ([], [], 0, None)


def test_a_strategys_parameter_space_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    base = {"symbol": "BARS.MC", "strategy": SWING}
    wrong = {**base, "strategy": {**SWING, "risk": {"max_bars": 0}}}
    unknown = {**base, "profile": "NOPE"}
    bodies = [
        wrong,
        unknown,
        {**base, "points": 1},
        {**base, "points": MAX_GRID_POINTS + 1},
        {**base, "max_combos": 1},
        {**base, "max_combos": MAX_GRID_COMBOS + 1},
    ]

    for body in bodies:
        assert client.post(PARAMETER_SPACE, json=body).status_code == 422
    assert not jobs.queue


# ── Conviction sizing (ADR-0065, ADR-0066) ──────────────────────────

CONVICTION = "/api/v1/jobs/conviction"


def test_a_strategys_signals_are_labelled_and_its_meta_model_judged_on_unseen_trades(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    barriers = {"profit_mult": 1.5, "stop_mult": 1.0, "horizon": 5, "seed": 7}
    backtest = {"symbol": "BARS.MC", "strategy": SWING}

    submitted = client.post(CONVICTION, json={**backtest, **barriers})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()
    direct = client.post(BACKTESTS, json=backtest).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("conviction", "succeeded", 1.0)
    assert {name: job["parameters"][name] for name in barriers} == barriers
    result = job["result"]
    assert result["definition_hash"] == direct["definition_hash"]
    labels, model = result["labels"], result["model"]
    assert labels["labelled"] == labels["targets"] + labels["stops"] + labels["timeouts"]
    unlabelled = labels["warming"] + labels["flat"] + labels["unresolved"]
    assert labels["labelled"] + unlabelled == result["signals"]
    assert (labels["profit_mult"], labels["stop_mult"], labels["horizon"]) == (1.5, 1.0, 5)
    assert 1 <= labels["held"] <= 5
    assert 0 <= labels["right"] <= 1
    assert result["hurdle"] > 0
    assert model["refusal"] is None
    assert model["features"]
    assert 0 < model["train"] < model["events"] <= labels["labelled"]
    evaluation = model["evaluation"]
    assert evaluation["trades"] <= model["events"] - model["train"]
    assert evaluation["edge"] == pytest.approx(evaluation["precision"] - evaluation["baseline"])
    assert evaluation["taken_share"] == pytest.approx(evaluation["selected"] / evaluation["trades"])
    # a random walk has nothing for the meta-model to learn: nothing is sized
    assert evaluation["usable"] is False
    assert (result["applied"], result["refusal"]) == (False, "no_edge")
    assert (result["sizes"], result["taken"], result["flat"], result["sized"]) == (
        [],
        0,
        None,
        None,
    )
    assert (result["sharpe_flat"], result["sharpe_sized"], result["improves"]) == (None, None, None)


def test_a_usable_meta_model_sizes_the_unseen_stretch_against_the_strategy_as_it_is(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # judging is the core's: here every meta-model passes, to see what an applied overlay says
    monkeypatch.setattr(MetaEvaluation, "usable", property(lambda _: True))

    submitted = client.post(CONVICTION, json={"symbol": "BARS.MC", "strategy": SWING})
    work(client, jobs, toolkit)
    result = client.get(submitted.headers["Location"]).json()["result"]

    assert (result["applied"], result["refusal"]) == (True, None)
    assert result["floor"] == 0.5
    fractions = [size["fraction"] for size in result["sizes"]]
    assert fractions
    assert all(0 <= fraction <= 1 for fraction in fractions)
    assert result["taken"] == sum(fraction > 0 for fraction in fractions)
    flat, sized = result["flat"], result["sized"]
    assert (flat["start"], flat["end"]) == (sized["start"], sized["end"])
    assert flat["start"] <= result["sizes"][0]["time"]
    assert result["sharpe_flat"] == pytest.approx(flat["significance"]["sharpe"])
    assert result["sharpe_sized"] == pytest.approx(sized["significance"]["sharpe"])
    assert result["improves"] is (result["sharpe_sized"] > result["sharpe_flat"])


def test_too_few_signals_are_not_labelled_nor_modelled(
    client: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    submitted = client.post(CONVICTION, json={"symbol": "BARS.MC", "strategy": "sma_crossover"})
    work(client, jobs, toolkit)
    result = client.get(submitted.headers["Location"]).json()["result"]

    assert (result["applied"], result["refusal"]) == (False, "insufficient_events")
    assert 0 < result["signals"] < 60
    assert (result["labels"], result["model"], result["sizes"]) == (None, None, [])


def test_the_conviction_reports_its_stage(client: TestClient, toolkit: AsyncToolkit) -> None:
    class Recorded(Progress):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float | None, str | None]] = []

        def update(self, fraction: float | None = None, stage: str | None = None) -> None:
            super().update(fraction, stage)
            self.seen.append(self.snapshot())

    progress = Recorded()
    parameters: dict[str, JsonValue] = {"symbol": "BARS.MC", "strategy": "sma_crossover"}
    context = JobContext(
        parameters=parameters, toolkit=toolkit, settings=ApiSettings(), progress=progress, owner="o"
    )

    assert client.portal is not None
    client.portal.call(HANDLERS[CONVICTION_KIND], context)

    assert progress.seen == [(0.0, "modelling"), (1.0, "summarising")]


def test_a_conviction_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    base = {"symbol": "BARS.MC", "strategy": SWING}
    bodies = [
        {**base, "strategy": {**SWING, "risk": {"max_bars": 0}}},
        {**base, "profile": "NOPE"},
        {**base, "profit_mult": 0},
        {**base, "stop_mult": MAX_MULTIPLE + 1},
        {**base, "horizon": 0},
        {**base, "horizon": MAX_HORIZON + 1},
        {**base, "seed": -1},
    ]

    for body in bodies:
        assert client.post(CONVICTION, json=body).status_code == 422
    assert not jobs.queue


# ── The Laboratory (ADR-0060) ───────────────────────────────────────

LABORATORY = "/api/v1/jobs/laboratory"


# `fast` searches hundreds of strategies: a smaller one keeps the test in seconds
SMALL = LaboratoryConfig(
    search=GeneticConfig(
        population_size=8, generations=3, elitism=1, random_injection=1, hall_of_fame_size=4
    ),
    budget=RobustnessBudget(neighbours=2, permutations=10, simulations=20, splits=2),
    finalists=1,
    attempts=2,
    restarts=2,
    trials=8,
)


def test_the_laboratory_searches_in_the_background_and_gates_what_it_found(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(toolkit_module, "LABORATORY_PRESETS", {"fast": SMALL})

    submitted = client.post(LABORATORY, json={"symbol": "BARS.MC", "preset": "fast", "seed": 3})
    work(client, jobs, toolkit)
    job = client.get(submitted.headers["Location"]).json()

    assert submitted.status_code == 202
    assert (job["kind"], job["status"], job["progress"]) == ("laboratory", "succeeded", 1.0)
    result = job["result"]
    assert (result["symbol"], result["preset"], result["seed"]) == ("BARS.MC", "fast", 3)
    assert result["start"] < result["holdout_start"] <= result["end"]
    assert result["tried"] >= result["sampled"] > 0  # its N, every distinct strategy scored
    assert {generation["round"] for generation in result["generations"]} == {0, 1}
    assert [g["index"] for g in result["generations"][:3]] == [0, 1, 2]
    assert all(g["evaluations"] > 0 for g in result["generations"])
    assert 0 < len(result["hall_of_fame"]) <= 10
    for gated in result["gated"]:
        assert gated["standing"] in {"validated", "candidate", "rejected"}
        assert gated["verdict"]["verdict"] in {"robust", "fragile", "overfit"}
        assert len(gated["definition_hash"]) == 12
        assert gated["holdout"]["trades"] >= 0
        deflated = gated["deflated"]
        if deflated is not None:  # judged against the trials made by then
            assert 0 < deflated["trials"] <= result["deflated_by"]
            assert 0 <= deflated["dsr"] <= 1
        miss = gated["near_miss"]
        if miss is not None:  # one obstacle alone kept a rejected candidate out
            assert gated["standing"] == "rejected"
            assert miss["obstacle"] in {"score", "overfitting", "instability"}
        if miss is not None and miss["obstacle"] == "score":
            assert miss["observed"] == gated["verdict"]["score"] < miss["required"]
        permutation = gated["permutation"]  # against the best of what the gate sampled
        assert permutation["rivals"] > 0
        assert permutation["null"] == sorted(permutation["null"])
        assert len(permutation["null"]) + permutation["untraded"] == permutation["permutations"]
    frontier = result["frontier"]  # what nothing it scored beats on all three objectives
    gated_hashes = {g["definition_hash"] for g in result["gated"]}
    assert frontier
    sharpe = [point["out_of_sample"] for point in frontier]
    assert sharpe == sorted(sharpe, reverse=True)
    for point in frontier:
        assert point["max_drawdown"] <= 0 <= point["overfit_gap"]
        assert point["gated"] == (point["definition_hash"] in gated_hashes)
    luck = result["luck"]
    assert 0 < luck["sampled"] <= result["sampled"]
    assert luck["variance"] >= 0
    curve = luck["curve"]
    assert (curve[0]["trials"], curve[-1]["trials"]) == (1, result["deflated_by"])
    assert curve[-1]["expected"] == pytest.approx(luck["expected"])
    assert luck["alone"] == luck["expected"]  # no earlier search of this market
    best = result["hall_of_fame"][0]["strategy"]
    assert client.post(BACKTESTS, json={"symbol": "BARS.MC", "strategy": best}).status_code == 200


def test_a_near_miss_is_published_with_its_obstacle_and_margin(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(toolkit_module, "LABORATORY_PRESETS", {"fast": SMALL})
    capped = NearMiss(Obstacle.OVERFITTING, observed=0.6, required=0.5)
    monkeypatch.setattr(Finalist, "near_miss", property(lambda _: capped))

    submitted = client.post(LABORATORY, json={"symbol": "BARS.MC", "preset": "fast", "seed": 3})
    work(client, jobs, toolkit)
    result = client.get(submitted.headers["Location"]).json()["result"]

    assert result["gated"]
    for gated in result["gated"]:
        miss = gated["near_miss"]
        assert (miss["obstacle"], miss["observed"], miss["required"]) == ("overfitting", 0.6, 0.5)
        assert miss["gap"] == pytest.approx(0.1)
        assert miss["gap_ratio"] == pytest.approx(0.2)


def test_the_book_of_a_search_is_published_with_its_variants_and_how_it_held_together(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        toolkit_module, "LABORATORY_PRESETS", {"fast": replace(SMALL, finalists=3, attempts=3)}
    )
    monkeypatch.setattr(Finalist, "robust", property(lambda _: True))  # every candidate passes

    submitted = client.post(LABORATORY, json={"symbol": "BARS.MC", "preset": "fast", "seed": 3})
    work(client, jobs, toolkit)
    result = client.get(submitted.headers["Location"]).json()["result"]
    book = result["book"]
    gated = {g["definition_hash"]: g for g in result["gated"]}
    members = [m["definition_hash"] for m in book["members"]]

    assert len(members) + len(book["variants"]) == min(len(gated), 3)  # the finalists, all placed
    fitness = [m["fitness"] for m in book["members"]]
    assert fitness == sorted(fitness, reverse=True)
    for member in book["members"]:  # alone on the holdout, as the gate's holdout saw it
        alone = gated[member["definition_hash"]]["holdout"]
        assert member["holdout"]["total_return"] == pytest.approx(alone["total_return"])
        assert member["holdout"]["significance"]["sharpe"] == pytest.approx(alone["sharpe"])
    for variant in book["variants"]:
        assert variant["of"] in members
        assert abs(variant["correlation"]) >= book["threshold"] == 0.7
    matrix = book["correlation"]
    assert [len(row) for row in matrix] == [len(members)] * len(members)
    assert all(matrix[i][i] == 1.0 for i in range(len(members)))
    assert len(members) >= 2  # the seed finds two sources: the holdings are published
    equal, hrp = book["equal"], book["hrp"]
    assert equal["weights"] == pytest.approx([1 / len(members)] * len(members))
    assert sum(hrp["weights"]) == pytest.approx(1.0)
    assert equal["effective_bets"] == pytest.approx(len(members))
    assert 1.0 <= hrp["effective_bets"] <= len(members) + 1e-9
    for held in (equal, hrp):
        assert held["diversification"] >= 1.0 - 1e-9  # never riskier than its parts
    bars = {r["holdout"]["significance"]["bars"] for r in [*book["members"], equal, hrp]}
    assert len(bars) == 1  # every line is measured on the same holdout
    for record in (r["holdout"] for r in [*book["members"], equal, hrp]):
        assert record["max_drawdown"] <= 0
        sharpe = record["significance"]
        assert sharpe["low"] <= sharpe["sharpe"] <= sharpe["high"]
        assert 0.0 <= sharpe["psr"] <= 1.0
    joint = sum(
        w * m["holdout"]["total_return"]
        for w, m in zip(equal["weights"], book["members"], strict=True)
    )
    assert equal["holdout"]["total_return"] == pytest.approx(joint)  # split once, never rebalanced


def test_each_search_is_deflated_by_the_searches_of_its_market_before_it(
    client: TestClient,
    jobs: InMemoryJobRepository,
    toolkit: AsyncToolkit,
    searches: InMemorySearchRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(toolkit_module, "LABORATORY_PRESETS", {"fast": SMALL})
    urls = []
    for body in ({"symbol": "BARS.MC", "seed": 3}, {"symbol": "BARS.MC", "seed": 4}):
        urls.append(client.post(LABORATORY, json=body).headers["Location"])
        work(client, jobs, toolkit, searches)
    first, second = (client.get(url).json()["result"] for url in urls)

    assert (first["prior_tried"], first["deflated_by"]) == (0, first["tried"])
    assert second["prior_tried"] == first["tried"]  # another seed, the same market
    assert second["deflated_by"] == first["tried"] + second["tried"]
    assert second["luck"]["curve"][-1]["trials"] == second["deflated_by"]
    assert second["luck"]["expected"] >= second["luck"]["alone"]  # the earlier trials raise it
    listed = client.get("/api/v1/laboratory/searches").json()
    assert [s["seed"] for s in listed["searches"]] == [4, 3]
    assert [s["prior_tried"] for s in listed["searches"]] == [first["tried"], 0]
    assert listed["searches"][0]["symbol"] == "BARS.MC"
    assert (
        listed["searches"][0]["finalists"]
        == [g["definition_hash"] for g in second["gated"] if g["standing"] != "rejected"][
            : SMALL.finalists
        ]
    )
    (family,) = listed["families"]
    assert (family["symbol"], family["frequency"], family["searches"]) == ("BARS.MC", "1d", 2)
    assert family["tried"] == second["deflated_by"]
    kept = client.get("/api/v1/laboratory/strategies").json()["strategies"]
    finalists = listed["searches"][0]["finalists"] + listed["searches"][1]["finalists"]
    assert [s["definition_hash"] for s in kept] == finalists  # each search keeps its own
    gated = {g["definition_hash"]: g for g in second["gated"]}
    for saved in kept[: len(listed["searches"][0]["finalists"])]:
        judged = gated[saved["definition_hash"]]
        assert (saved["strategy"], saved["standing"]) == (judged["strategy"], judged["standing"])
        assert saved["fitness"] == pytest.approx(judged["fitness"])
        assert saved["score"] == judged["verdict"]["score"]
        assert saved["holdout_sharpe"] == judged["holdout"]["sharpe"]
        assert saved["holdout_return"] == pytest.approx(judged["holdout"]["total_return"])
        assert saved["holdout_trades"] == judged["holdout"]["trades"]


def test_the_laboratory_is_checked_before_it_is_queued(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    unknown = {"symbol": "BARS.MC", "profile": "NOPE"}
    preset = {"symbol": "BARS.MC", "preset": "quick"}

    assert client.post(LABORATORY, json=unknown).status_code == 422
    assert client.post(LABORATORY, json=preset).status_code == 422
    assert not jobs.queue


# ── Copying a leader (ADR-0062) ─────────────────────────────────────

COPY = f"{BACKTESTS}/copy"


def _leader(*trades: tuple[str, str, float], **extra: Any) -> Body:
    """A SYNTHETIC leader's trades in BARS.MC: (side, Madrid noon of a date, price)."""
    return {
        "symbol": "BARS.MC",
        "leader": "synthetic-leader",
        "source": "synthetic",
        "trades": [
            {"executed_at": f"{day}T12:00:00+01:00", "side": side, "quantity": 2, "price": price}
            for side, day, price in trades
        ],
        **extra,
    }


def test_a_leaders_trades_are_copied_after_they_are_published(client: TestClient) -> None:
    body = _leader(("buy", "2023-06-01", 100.0), ("sell", "2023-09-01", 110.0), delays=2)
    response = client.post(COPY, json=body)

    assert response.status_code == 200
    copy = response.json()
    assert copy["start"] == "2023-06-01"  # from the day of the leader's first trade
    assert copy["leader_return"] == pytest.approx(0.1)  # at their own prices
    assert copy["leader_trips"] == 1
    assert copy["median_lag_seconds"] == 0
    assert [d["delay"] for d in copy["delays"]] == [0, 1, 2]
    assert copy["delays"][0]["total_return"] == pytest.approx(copy["copy_return"])
    assert len(copy["copied"]) == 1
    assert copy["copied"][0]["entry_time"] == "2023-06-02"  # the open after it was published
    assert copy["market"]["profile"]["key"] == "XMAD"
    assert copy["costs"]["tax"] > 0
    gap = copy["leader_return"] - copy["copy_return"]
    assert gap == pytest.approx(copy["bars_cost"] + copy["costs_cost"])
    assert isinstance(copy["off_range"], int)
    assert copy["equity"][-1]["value"] > 0


def test_a_late_publication_is_copied_when_it_was_known(client: TestClient) -> None:
    body = _leader(("buy", "2023-06-01", 100.0))
    body["trades"][0]["published_at"] = "2023-06-05T18:00:00+00:00"  # a filing days later
    copy = client.post(COPY, json=body).json()

    assert copy["copied"][0]["entry_time"] == "2023-06-06"
    assert copy["median_lag_seconds"] == pytest.approx((4 * 24 + 7) * 3600)


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"delays": 61}, ["body", "delays"]),
        ({"trades": []}, ["body", "trades"]),
        ({"leader": ""}, ["body", "leader"]),
    ],
)
def test_a_copy_is_checked_before_it_runs(
    client: TestClient, change: Body, location: list[str]
) -> None:
    response = client.post(COPY, json={**_leader(("buy", "2023-06-01", 100.0)), **change})

    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == location


def test_a_trade_without_its_time_zone_is_refused(client: TestClient) -> None:
    body = _leader(("buy", "2023-06-01", 100.0))
    body["trades"][0]["executed_at"] = "2023-06-01T12:00:00"
    response = client.post(COPY, json=body)

    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == ["body", "trades", "0", "executed_at"]


@pytest.mark.parametrize(
    ("published", "detail"),
    [
        ("2023-05-01T12:00:00+00:00", "before it happened"),
        (None, "None of synthetic-leader's 1 trades"),
    ],
)
def test_what_the_core_refuses_is_a_problem(
    client: TestClient, published: str | None, detail: str
) -> None:
    body = _leader(("buy", "2023-06-01", 100.0), start="2023-07-01")
    if published is not None:
        body["trades"][0]["published_at"] = published
    response = client.post(COPY, json=body)

    assert response.status_code == 422
    assert detail in response.json()["detail"]


COMPARE = f"{BACKTESTS}/compare"


def test_strategies_are_compared_in_pairs_on_the_same_bars(client: TestClient) -> None:
    names = ["sma_crossover", "ema_trend", "macd_crossover"]
    response = client.post(
        COMPARE, json={"symbol": "BARS.MC", "strategies": names, "start": "2024-06-03"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "BARS.MC"
    assert body["start"] == "2024-06-03"
    assert body["level"] == 0.05
    assert body["market"]["profile"]["key"] == "XMAD"  # every one paid the same costs
    strategies = body["strategies"]
    assert [s["name"] for s in strategies] == names
    assert [s["definition_hash"] for s in strategies] == [
        CLASSICS[name].definition_hash for name in names
    ]
    for strategy in strategies:
        assert len(strategy["equity"]) == body["bars"]
        assert strategy["significance"]["bars"] == body["bars"]
    pairs = body["pairs"]
    assert [(p["first"], p["second"]) for p in pairs] == [(0, 1), (0, 2), (1, 2)]
    for pair in pairs:
        assert -1 <= pair["correlation"] <= 1
        difference = pair["difference"]
        assert difference["low"] <= difference["point"] <= difference["high"]
        assert difference["observations"] == body["bars"]
        assert pair["adjusted_p"] >= difference["p_value"]  # Holm only ever raises them
        assert pair["significant"] == (pair["adjusted_p"] <= body["level"])
    sharpes = [s["significance"]["sharpe"] for s in strategies]
    assert pairs[0]["difference"]["point"] == pytest.approx(sharpes[0] - sharpes[1])
    assert pairs[0]["better"] == 0  # the crossover beats the trend beyond noise...
    assert pairs[1]["better"] is None  # ...but not the MACD
    # Alone, the trend's gap to the MACD would be a finding; among three pairs it is not.
    assert pairs[2]["difference"]["p_value"] < body["level"] < pairs[2]["adjusted_p"]
    assert pairs[2]["better"] is None
    assert body["leader"] is None  # nobody beats everybody
    assert body["untested"] == 0
    diversifying = pairs[body["most_diversifying"]]
    assert abs(diversifying["correlation"]) == min(abs(p["correlation"]) for p in pairs)


def test_the_one_that_beats_every_other_beyond_noise_leads(client: TestClient) -> None:
    response = client.post(
        COMPARE,
        json={
            "symbol": "BARS.MC",
            "strategies": ["ema_trend", "sma_crossover"],
            "start": "2024-06-03",
        },
    )

    body = response.json()
    assert body["leader"] == 1
    assert body["pairs"][0]["better"] == 1
    assert body["most_diversifying"] == 0


def test_a_strategy_that_never_traded_leaves_its_pairs_untested(client: TestClient) -> None:
    response = client.post(
        COMPARE,
        json={
            "symbol": "BARS.MC",
            "strategies": ["sma_crossover", "rsi_reversal", "ema_trend"],
            "start": "2024-06-03",
        },
    )

    body = response.json()
    assert body["strategies"][1]["trades"] == 0
    assert body["untested"] == 2
    for pair in (body["pairs"][0], body["pairs"][2]):
        assert pair["correlation"] is None
        assert pair["difference"] is None
        assert pair["adjusted_p"] is None
        assert pair["better"] is None
    # The one pair measured is a family of one: Holm leaves its p-value as it is.
    measured = body["pairs"][1]
    assert measured["adjusted_p"] == pytest.approx(measured["difference"]["p_value"])
    assert body["leader"] is None  # it beat one; the other could not be compared
    assert body["most_diversifying"] == 1


def test_a_strategy_as_data_is_compared_with_a_named_one(client: TestClient) -> None:
    response = client.post(
        COMPARE,
        json={
            "symbol": "BARS.MC",
            "strategies": [SWING, "sma_crossover"],
            "commission_bps": 5,
            "level": 0.01,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert [s["name"] for s in body["strategies"]] == [None, "sma_crossover"]
    assert body["strategies"][0]["strategy"]["risk"]["stop_loss_pct"] == 0.05
    assert body["market"]["commission_bps"] == 5
    assert body["level"] == 0.01
    assert len(body["pairs"]) == 1


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"strategies": ["sma_crossover"]}, ["body", "strategies"]),
        (
            {"strategies": ["sma_crossover", "rsi_reversal", "ema_trend", "macd_crossover", "x"]},
            ["body", "strategies"],
        ),
        ({"level": 0.2}, ["body", "level"]),
        ({"level": 0}, ["body", "level"]),
    ],
)
def test_a_comparison_is_checked_before_it_runs(
    client: TestClient, change: Body, location: list[str]
) -> None:
    body = {"symbol": "BARS.MC", "strategies": ["sma_crossover", "rsi_reversal"], **change}
    response = client.post(COMPARE, json=body)

    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == location


def test_a_strategy_cannot_be_compared_with_itself(client: TestClient) -> None:
    response = client.post(
        COMPARE, json={"symbol": "BARS.MC", "strategies": ["sma_crossover", "sma_crossover"]}
    )

    assert response.status_code == 422
    assert "with itself" in response.json()["detail"]
