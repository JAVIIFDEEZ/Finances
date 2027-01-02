"""Incubation over HTTP, on SYNTHETIC series: fix a strategy now, judge it later (ADR-0075).

The store's clock is the only source of ``fixed_at``; a test that needs bars after it gives
the store a clock in the past of the synthetic history, as a strategy fixed back then.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from investinglab.analytics.search import STRATEGIES
from investinglab.domain.incubation import IncubationCheck, IncubationPolicy
from investinglab_api.app import create_app
from investinglab_api.jobs import HANDLERS, INCUBATION, JobContext, Progress, run_job
from investinglab_api.mappers import strategy_in
from investinglab_api.schemas.incubation import IncubationOut, IncubationVerdictOut
from investinglab_api.settings import ApiSettings
from support.repositories import InMemoryIncubationStore

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.config import Settings
    from investinglab.ports import JsonValue
    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository

    type Body = dict[str, Any]

URL = "/api/v1/incubations"
JOB = "/api/v1/jobs/incubation"
FIXED = datetime(2024, 6, 3, 9, 30, tzinfo=UTC)
"""A moment inside the synthetic history: there are bars after it to judge."""
GATE = IncubationPolicy()
FIX: Body = {"symbol": "BARS.MC", "strategy": "sma_crossover"}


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


@pytest.fixture
def earlier(
    toolkit: AsyncToolkit, core_settings: Settings, jobs: InMemoryJobRepository
) -> Iterator[TestClient]:
    """A client whose store fixed its strategies at :data:`FIXED`."""
    store = InMemoryIncubationStore(clock=lambda: FIXED)
    app = create_app(
        ApiSettings(),
        core_settings=core_settings,
        toolkit=toolkit,
        jobs_repository=jobs,
        incubation_store=store,
    )
    with TestClient(app) as client:
        yield client


# ── Fixing a strategy ────────────────────────────────────────────────


def test_a_strategy_is_fixed_at_the_moment_the_api_received_it(client: TestClient) -> None:
    before = datetime.now(UTC)
    response = client.post(URL, json=FIX)
    after = datetime.now(UTC)

    assert response.status_code == 201
    fixed = response.json()
    assert response.headers["Location"].endswith(f"{URL}/{fixed['id']}")
    spec = STRATEGIES["sma_crossover"].spec
    assert (fixed["symbol"], fixed["frequency"], fixed["name"]) == (
        "BARS.MC",
        "1d",
        "sma_crossover",
    )
    assert fixed["definition_hash"] == spec.definition_hash
    assert fixed["strategy"] == strategy_in(spec).model_dump(mode="json")
    assert before <= datetime.fromisoformat(fixed["fixed_at"]) <= after
    assert fixed["policy"] == {
        "min_days": GATE.min_days,
        "min_trades": GATE.min_trades,
        "require_profitable": GATE.require_profitable,
        "min_psr": GATE.min_psr,
        "benchmark_sharpe": GATE.benchmark_sharpe,
        "decay_min_trades": GATE.decay.min_trades,
        "max_drawdown": GATE.decay.max_drawdown,
        "max_loss": GATE.decay.max_loss,
    }
    assert client.get(response.headers["Location"]).json() == fixed


def test_fixing_the_same_strategy_again_returns_the_first_untouched(client: TestClient) -> None:
    first = client.post(URL, json=FIX).json()
    definition = strategy_in(STRATEGIES["sma_crossover"].spec).model_dump(mode="json")

    again = client.post(
        URL,
        json={**FIX, "strategy": definition, "commission_bps": 50.0, "policy": {"min_days": 90}},
    )

    assert again.status_code == 200
    assert again.json() == first
    assert again.headers["Location"].endswith(f"{URL}/{first['id']}")
    other = client.post(URL, json={**FIX, "symbol": "HOURLY.MC", "frequency": "1h"})
    assert other.status_code == 201
    assert len(client.get(URL).json()["incubations"]) == 2


def test_a_drawn_strategy_is_kept_as_its_definition(client: TestClient) -> None:
    strategy = {
        "entry": {
            "conditions": [
                {
                    "type": "slope",
                    "indicator": "SMA",
                    "params": {"window": 7},
                    "op": "rising",
                    "bars": 2,
                }
            ]
        },
        "exit": {
            "conditions": [
                {
                    "type": "slope",
                    "indicator": "SMA",
                    "params": {"window": 7},
                    "op": "falling",
                    "bars": 1,
                }
            ]
        },
        "risk": {"stop_loss_pct": 0.05},
    }

    fixed = client.post(URL, json={**FIX, "strategy": strategy}).json()

    assert fixed["name"] is None
    assert fixed["strategy"]["risk"]["stop_loss_pct"] == 0.05


def test_the_client_never_chooses_when_a_strategy_was_fixed(client: TestClient) -> None:
    response = client.post(URL, json={**FIX, "fixed_at": "2020-01-02T00:00:00Z"})

    assert response.status_code == 422
    assert client.get(URL).json()["incubations"] == []


def test_a_stricter_policy_is_kept_as_it_was_asked(client: TestClient) -> None:
    policy = {
        "min_days": 60.5,
        "min_trades": 20,
        "require_profitable": True,
        "min_psr": 0.99,
        "benchmark_sharpe": 0.5,
        "decay_min_trades": 0,
        "max_drawdown": 0.1,
        "max_loss": 0.05,
    }

    fixed = client.post(URL, json={**FIX, "policy": policy})

    assert fixed.status_code == 201
    assert fixed.json()["policy"] == policy


@pytest.mark.parametrize(
    "body",
    [
        {**FIX, "policy": {"min_days": 13}},
        {**FIX, "policy": {"min_trades": 4}},
        {**FIX, "policy": {"min_psr": 0.9}},
        {**FIX, "policy": {"min_psr": 1}},
        {**FIX, "policy": {"benchmark_sharpe": -0.5}},
        {**FIX, "policy": {"decay_min_trades": 6}},
        {**FIX, "policy": {"max_drawdown": 0.25}},
        {**FIX, "policy": {"max_loss": 0.5}},
        {**FIX, "policy": {"reject_decayed": False}},
        {**FIX, "frequency": "1w"},
        {**FIX, "profile": "NOPE"},
        {**FIX, "strategy": "nope"},
        {**FIX, "strategy": {"entry": {"conditions": []}, "exit": {"conditions": []}}},
        {**FIX, "symbol": ""},
        {**FIX, "initial_capital": 0},
        {**FIX, "commission_bps": -1},
    ],
    ids=lambda body: next(iter(body.get("policy", {})), None) or str(sorted(body)),
)
def test_a_plan_that_asks_less_or_breaks_a_rule_is_never_kept(
    client: TestClient, body: Body
) -> None:
    response = client.post(URL, json=body)

    assert response.status_code == 422
    assert response.json()["type"].endswith("#invalid-request")
    assert client.get(URL).json()["incubations"] == []


@pytest.mark.parametrize(
    ("body", "status", "problem"),
    [
        ({**FIX, "symbol": "NOWHERE.MC"}, 404, "data-not-found"),
        ({**FIX, "frequency": "1h"}, 503, "data-unavailable"),  # no hourly bars of it
        ({**FIX, "symbol": "USDEUR=X"}, 422, "invalid-request"),  # no costs where it trades
    ],
    ids=["unknown", "no-bars", "no-costs"],
)
def test_a_strategy_that_could_never_be_judged_is_never_fixed(
    client: TestClient, body: Body, status: int, problem: str
) -> None:
    response = client.post(URL, json=body)

    assert response.status_code == status
    assert response.json()["type"].endswith(f"#{problem}")
    assert client.get(URL).json()["incubations"] == []


def test_a_market_without_costs_of_its_own_is_fixed_with_those_named(client: TestClient) -> None:
    response = client.post(URL, json={**FIX, "symbol": "USDEUR=X", "profile": "XMAD"})

    assert response.status_code == 201
    assert response.json()["profile"] == "XMAD"


def test_incubations_are_listed_from_the_most_recently_fixed(client: TestClient) -> None:
    first = client.post(URL, json=FIX).json()
    second = client.post(URL, json={**FIX, "symbol": "AAA.MC"}).json()

    listed = client.get(URL).json()["incubations"]

    assert [item["id"] for item in listed] == [second["id"], first["id"]]


def test_an_unknown_incubation_is_not_found(client: TestClient) -> None:
    response = client.get(f"{URL}/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["type"].endswith("#not-found")


def test_another_owners_incubation_does_not_exist(
    toolkit: AsyncToolkit, core_settings: Settings, jobs: InMemoryJobRepository
) -> None:
    store = InMemoryIncubationStore()

    def app(owner: str) -> TestClient:
        settings = ApiSettings(local_owner=owner)
        return TestClient(
            create_app(
                settings,
                core_settings=core_settings,
                toolkit=toolkit,
                jobs_repository=jobs,
                incubation_store=store,
            )
        )

    with app("alice") as alice, app("bob") as bob:
        fixed = alice.post(URL, json=FIX).json()

        assert bob.get(f"{URL}/{fixed['id']}").status_code == 404
        assert bob.get(URL).json()["incubations"] == []
        assert bob.post(JOB, json={"incubation_id": fixed["id"]}).status_code == 404
        assert not jobs.queue
        assert bob.post(URL, json=FIX).json()["id"] != fixed["id"]
        assert alice.get(f"{URL}/{fixed['id']}").status_code == 200


def test_without_a_database_incubations_are_unavailable(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        responses = [
            c.post(URL, json=FIX),
            c.get(URL),
            c.get(f"{URL}/{uuid4()}"),
            c.post(JOB, json={"incubation_id": str(uuid4())}),
        ]

    for response in responses:
        assert response.status_code == 503
        assert response.json()["type"].endswith("#persistence-not-configured")


# ── Its verdict, in the background ───────────────────────────────────


def test_an_incubation_is_judged_in_the_background_from_the_moment_it_was_fixed(
    earlier: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    fixed = earlier.post(URL, json=FIX).json()

    submitted = earlier.post(JOB, json={"incubation_id": fixed["id"]})
    queued = submitted.json()
    work(earlier, jobs, toolkit)
    job = earlier.get(submitted.headers["Location"]).json()

    assert submitted.status_code == 202
    assert submitted.headers["Retry-After"] == "1"
    assert (queued["kind"], queued["status"]) == ("incubation", "queued")
    assert queued["parameters"] == {"incubation": fixed}
    assert (job["status"], job["progress"]) == ("succeeded", 1.0)
    verdict = job["result"]
    assert verdict["incubation"] == fixed
    judged_at = datetime.fromisoformat(verdict["judged_at"])

    async def directly() -> Any:
        return await toolkit.incubation("BARS.MC", "sma_crossover", since=FIXED, as_of=judged_at)

    assert earlier.portal is not None
    expected = earlier.portal.call(directly)
    facts, evidence = expected.facts, expected.statistical
    assert verdict["checks"] == [
        {"check": check.value, "met": met} for check, met in expected.checks.items()
    ]
    assert verdict["missing"] == [check.value for check in expected.missing]
    assert verdict["incubated"] is expected.incubated
    assert (verdict["trades"], verdict["realized_pnl"]) == (facts.trades, facts.realized_pnl)
    assert verdict["days_running"] == facts.days_running
    assert verdict["last_bar"] == facts.last_bar.date().isoformat()
    assert verdict["currency"] == facts.currency == "EUR"
    assert verdict["statistical"]["observations"] == evidence.observations > 0
    assert verdict["statistical"]["psr"] == evidence.psr
    assert verdict["trades_remaining"] == max(0, GATE.min_trades - facts.trades)
    # against its backtest before it was fixed and against holding, neither gated
    comparison = expected.comparison
    assert comparison is not None
    promise, found = verdict["promise"], comparison.promise
    assert found is not None  # the SYNTHETIC bars go back years before it was fixed
    assert promise["backtest_end"] < FIXED.date().isoformat()
    assert promise["forward_observations"] == evidence.observations
    assert (promise["backtest_sharpe"], promise["forward_sharpe"]) == (found.earlier, found.later)
    assert promise["low"] <= promise["backtest_sharpe"] <= promise["high"]
    assert promise["below"] is (promise["p_below"] < 0.05)
    relative = comparison.relative
    assert relative is not None
    assert verdict["relative"]["bars"] == relative.bars
    assert verdict["relative"]["alpha"] == pytest.approx(relative.alpha)


def test_a_verdict_stored_before_the_comparison_still_reads(
    earlier: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    fixed = earlier.post(URL, json=FIX).json()
    submitted = earlier.post(JOB, json={"incubation_id": fixed["id"]})
    work(earlier, jobs, toolkit)
    verdict = earlier.get(submitted.headers["Location"]).json()["result"]

    stored = IncubationVerdictOut.model_validate(
        {key: value for key, value in verdict.items() if key not in {"promise", "relative"}}
    )

    assert (stored.promise, stored.relative) == (None, None)


def test_the_verdict_job_reports_its_stage(earlier: TestClient, toolkit: AsyncToolkit) -> None:
    class Recorded(Progress):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float | None, str | None]] = []

        def update(self, fraction: float | None = None, stage: str | None = None) -> None:
            super().update(fraction, stage)
            self.seen.append(self.snapshot())

    incubation = IncubationOut.model_validate(earlier.post(URL, json=FIX).json())
    progress = Recorded()
    parameters: dict[str, JsonValue] = {"incubation": incubation.model_dump(mode="json")}
    context = JobContext(
        parameters=parameters, toolkit=toolkit, settings=ApiSettings(), progress=progress, owner="o"
    )

    assert earlier.portal is not None
    found = earlier.portal.call(HANDLERS[INCUBATION], context)

    assert progress.seen == [(0.0, "backtesting"), (1.0, "summarising")]
    assert isinstance(found, dict)
    assert [check["check"] for check in found["checks"]] == [str(c) for c in IncubationCheck]


def test_judging_an_unknown_incubation_queues_nothing(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    response = client.post(JOB, json={"incubation_id": str(uuid4())})

    assert response.status_code == 404
    assert not jobs.queue
    assert client.post(JOB, json={"incubation_id": "nope"}).status_code == 422
    assert client.post(JOB, json={}).status_code == 422


def test_a_verdict_job_reads_back_with_its_incubation(
    earlier: TestClient, jobs: InMemoryJobRepository
) -> None:
    fixed = earlier.post(URL, json=FIX).json()
    job_id = earlier.post(JOB, json={"incubation_id": fixed["id"]}).json()["id"]

    read = earlier.get(f"/api/v1/jobs/{job_id}").json()

    assert read["kind"] == "incubation"
    assert read["parameters"]["incubation"]["id"] == fixed["id"]
    assert UUID(read["id"]) == jobs.queue[0][1]
