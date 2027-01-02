"""A portfolio's incubation over HTTP, on SYNTHETIC series (ADR-0090).

The store's clock is the only source of ``fixed_at``; a test that needs bars after it gives
the store a clock in the past of the synthetic history, as a portfolio fixed back then.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from investinglab.analytics.search import STRATEGIES
from investinglab.domain.incubation import IncubationCheck, IncubationPolicy, family_psr
from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan, PortfolioMember
from investinglab_api.app import create_app
from investinglab_api.jobs import (
    HANDLERS,
    PORTFOLIO_INCUBATION,
    JobContext,
    Progress,
    run_job,
)
from investinglab_api.mappers import strategy_in
from investinglab_api.schemas.portfolio_incubation import PortfolioIncubationOut
from investinglab_api.settings import ApiSettings
from support.factories import business_days
from support.repositories import InMemoryPortfolioIncubationStore

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.config import Settings
    from investinglab.ports import JsonValue
    from investinglab.toolkit import AsyncToolkit
    from support.repositories import InMemoryJobRepository

    type Body = dict[str, Any]

URL = "/api/v1/portfolio-incubations"
JOB = "/api/v1/jobs/portfolio-incubation"
FIXED = datetime(2024, 6, 3, 9, 30, tzinfo=UTC)
"""A moment inside the synthetic history: there are bars after it to judge."""
GATE = IncubationPolicy()
LAST = business_days(600, start="2023-01-02")[-1]
"""The last session of the synthetic history (``conftest.DAYS``)."""
MEMBERS: list[Body] = [
    {"symbol": "BARS.MC", "strategy": "sma_crossover", "weight": 0.6},
    {"symbol": "AAA.MC", "strategy": "ema_trend", "weight": 0.4},
]
FIX: Body = {"members": MEMBERS}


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


def _app(
    toolkit: AsyncToolkit,
    core_settings: Settings,
    jobs: InMemoryJobRepository,
    store: InMemoryPortfolioIncubationStore,
    owner: str = "local",
) -> TestClient:
    return TestClient(
        create_app(
            ApiSettings(local_owner=owner),
            core_settings=core_settings,
            toolkit=toolkit,
            jobs_repository=jobs,
            portfolio_incubation_store=store,
        )
    )


@pytest.fixture
def earlier(
    toolkit: AsyncToolkit, core_settings: Settings, jobs: InMemoryJobRepository
) -> Iterator[TestClient]:
    """A client whose store fixed its portfolios at :data:`FIXED`."""
    store = InMemoryPortfolioIncubationStore(clock=lambda: FIXED)
    with _app(toolkit, core_settings, jobs, store) as client:
        yield client


# ── Fixing a portfolio ───────────────────────────────────────────────


def test_a_portfolio_is_fixed_at_the_moment_the_api_received_it(client: TestClient) -> None:
    before = datetime.now(UTC)
    response = client.post(URL, json=FIX)
    after = datetime.now(UTC)

    assert response.status_code == 201
    fixed = response.json()
    assert response.headers["Location"].endswith(f"{URL}/{fixed['id']}")
    assert before <= datetime.fromisoformat(fixed["fixed_at"]) <= after
    sma, ema = STRATEGIES["sma_crossover"].spec, STRATEGIES["ema_trend"].spec
    assert [
        (m["symbol"], m["frequency"], m["name"], m["weight"], m["definition_hash"])
        for m in fixed["members"]
    ] == [
        ("BARS.MC", "1d", "sma_crossover", 0.6, sma.definition_hash),
        ("AAA.MC", "1d", "ema_trend", 0.4, ema.definition_hash),
    ]
    assert fixed["members"][0]["strategy"] == strategy_in(sma).model_dump(mode="json")
    plan = PortfolioIncubationPlan(
        members=(PortfolioMember("BARS.MC", sma, 0.6), PortfolioMember("AAA.MC", ema, 0.4))
    )
    assert fixed["definition_hash"] == plan.definition_hash
    assert fixed["initial_capital"] == 10_000.0
    assert fixed["policy"]["min_psr"] == GATE.min_psr
    assert client.get(response.headers["Location"]).json() == fixed


def test_fixing_the_same_portfolio_again_returns_the_first_untouched(client: TestClient) -> None:
    first = client.post(URL, json=FIX).json()
    costlier = [{**MEMBERS[1], "commission_bps": 50.0}, MEMBERS[0]]

    again = client.post(
        URL, json={"members": costlier, "initial_capital": 1e6, "policy": {"min_days": 90}}
    )

    assert again.status_code == 200
    assert again.json() == first
    assert again.headers["Location"].endswith(f"{URL}/{first['id']}")
    reweighted = [{**MEMBERS[0], "weight": 0.5}, {**MEMBERS[1], "weight": 0.5}]
    other = client.post(URL, json={"members": reweighted})
    assert other.status_code == 201
    assert len(client.get(URL).json()["portfolios"]) == 2


def test_the_client_never_chooses_when_a_portfolio_was_fixed(client: TestClient) -> None:
    response = client.post(URL, json={**FIX, "fixed_at": "2020-01-02T00:00:00Z"})

    assert response.status_code == 422
    assert client.get(URL).json()["portfolios"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"members": MEMBERS[:1]},
        {"members": [{**MEMBERS[0], "weight": 1 / 9, "symbol": f"S{i}"} for i in range(9)]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "weight": 0.3}]},
        {"members": [MEMBERS[0], {**MEMBERS[0], "weight": 0.4}]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "weight": 0}]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "frequency": "1w"}]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "profile": "NOPE"}]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "strategy": "nope"}]},
        {"members": [MEMBERS[0], {**MEMBERS[1], "commission_bps": -1}]},
        {**FIX, "initial_capital": 0},
        {**FIX, "policy": {"min_days": 13}},
        {**FIX, "policy": {"min_psr": 0.9}},
        {**FIX, "policy": {"max_drawdown": 0.25}},
    ],
    ids=[
        "one",
        "nine",
        "weights",
        "twice",
        "weightless",
        "weekly",
        "profile",
        "strategy",
        "commission",
        "capital",
        "days",
        "psr",
        "drawdown",
    ],
)
def test_a_portfolio_that_asks_less_or_breaks_a_rule_is_never_kept(
    client: TestClient, body: Body
) -> None:
    response = client.post(URL, json=body)

    assert response.status_code == 422
    assert response.json()["type"].endswith("#invalid-request")
    assert client.get(URL).json()["portfolios"] == []


@pytest.mark.parametrize(
    ("member", "status", "problem"),
    [
        ({"symbol": "NOWHERE.MC"}, 404, "data-not-found"),
        ({"frequency": "1h"}, 503, "data-unavailable"),  # no hourly bars of it
        ({"symbol": "USDEUR=X"}, 422, "invalid-request"),  # no costs where it trades
    ],
    ids=["unknown", "no-bars", "no-costs"],
)
def test_a_portfolio_with_a_member_that_could_never_be_judged_is_never_fixed(
    client: TestClient, member: Body, status: int, problem: str
) -> None:
    response = client.post(URL, json={"members": [MEMBERS[0], {**MEMBERS[1], **member}]})

    assert response.status_code == status
    assert response.json()["type"].endswith(f"#{problem}")
    assert client.get(URL).json()["portfolios"] == []


def test_a_member_without_costs_of_its_own_is_fixed_with_those_named(client: TestClient) -> None:
    fx = {**MEMBERS[1], "symbol": "USDEUR=X", "profile": "XMAD"}

    response = client.post(URL, json={"members": [MEMBERS[0], fx]})

    assert response.status_code == 201
    assert response.json()["members"][1]["profile"] == "XMAD"


def test_portfolios_are_listed_from_the_most_recently_fixed(client: TestClient) -> None:
    first = client.post(URL, json=FIX).json()
    reweighted = [{**MEMBERS[0], "weight": 0.5}, {**MEMBERS[1], "weight": 0.5}]
    second = client.post(URL, json={"members": reweighted}).json()

    listed = client.get(URL).json()["portfolios"]

    assert [item["id"] for item in listed] == [second["id"], first["id"]]


def test_an_unknown_portfolio_is_not_found(client: TestClient) -> None:
    response = client.get(f"{URL}/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["type"].endswith("#not-found")


def test_another_owners_portfolio_does_not_exist(
    toolkit: AsyncToolkit, core_settings: Settings, jobs: InMemoryJobRepository
) -> None:
    store = InMemoryPortfolioIncubationStore()

    with (
        _app(toolkit, core_settings, jobs, store, "alice") as alice,
        _app(toolkit, core_settings, jobs, store, "bob") as bob,
    ):
        fixed = alice.post(URL, json=FIX).json()

        assert bob.get(f"{URL}/{fixed['id']}").status_code == 404
        assert bob.get(URL).json()["portfolios"] == []
        assert bob.post(JOB, json={"portfolio_id": fixed["id"]}).status_code == 404
        assert not jobs.queue
        assert bob.post(URL, json=FIX).json()["id"] != fixed["id"]
        assert alice.get(f"{URL}/{fixed['id']}").status_code == 200


def test_without_a_database_portfolio_incubations_are_unavailable(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        responses = [
            c.post(URL, json=FIX),
            c.get(URL),
            c.get(f"{URL}/{uuid4()}"),
            c.post(JOB, json={"portfolio_id": str(uuid4())}),
        ]

    for response in responses:
        assert response.status_code == 503
        assert response.json()["type"].endswith("#persistence-not-configured")


# ── Its verdict, in the background ───────────────────────────────────


def test_a_portfolio_is_judged_in_the_background_from_the_moment_it_was_fixed(
    earlier: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    fixed = earlier.post(URL, json=FIX).json()

    submitted = earlier.post(JOB, json={"portfolio_id": fixed["id"]})
    queued = submitted.json()
    work(earlier, jobs, toolkit)
    job = earlier.get(submitted.headers["Location"]).json()

    assert submitted.status_code == 202
    assert submitted.headers["Retry-After"] == "1"
    assert (queued["kind"], queued["status"]) == ("portfolio_incubation", "queued")
    assert queued["parameters"] == {"portfolio": fixed, "family": 1}
    assert (job["status"], job["progress"]) == ("succeeded", 1.0)
    verdict = job["result"]
    assert verdict["portfolio"] == fixed
    judged_at = datetime.fromisoformat(verdict["judged_at"])
    plan = PortfolioIncubationOut.model_validate(fixed).to_plan()

    async def directly() -> Any:
        return await toolkit.portfolio_incubation(plan, since=FIXED, as_of=judged_at)

    assert earlier.portal is not None
    expected = earlier.portal.call(directly)
    facts = expected.verdict.facts
    assert verdict["checks"] == [
        {"check": check.value, "met": met} for check, met in expected.verdict.checks.items()
    ]
    assert verdict["incubated"] is expected.incubated
    assert (verdict["trades"], verdict["realized_pnl"]) == (facts.trades, facts.realized_pnl)
    assert verdict["sessions"] == expected.sessions == len(verdict["value"]) > 0
    assert verdict["currency"] == "EUR"
    assert verdict["periods_per_year"] == expected.periods_per_year
    assert verdict["statistical"]["observations"] == expected.sessions
    assert (verdict["statistical"]["family"], verdict["statistical"]["required_psr"]) == (1, 0.95)
    assert verdict["total_return"] == pytest.approx(math.expm1(sum(facts.daily_returns)))
    assert verdict["value"][-1]["value"] == pytest.approx(1 + verdict["total_return"])
    assert verdict["last_session"] == verdict["value"][-1]["session"]
    members = verdict["members"]
    assert [(m["symbol"], m["weight"]) for m in members] == [("BARS.MC", 0.6), ("AAA.MC", 0.4)]
    assert [m["trades"] for m in members] == [m.trades for m in expected.members]
    assert sum(m["trades"] for m in members) == verdict["trades"]
    comparison = expected.verdict.comparison
    assert comparison is not None
    assert comparison.promise is not None
    assert comparison.relative is not None
    promise, relative = verdict["promise"], verdict["relative"]
    assert promise is not None  # its members have history before it was fixed
    assert promise["backtest_end"] < FIXED.date().isoformat()
    assert promise["forward_sharpe"] == pytest.approx(comparison.promise.later)
    assert relative is not None
    assert relative["bars"] == expected.sessions - 1 == comparison.relative.bars


def test_a_portfolio_is_judged_among_every_portfolio_its_owner_fixed(
    earlier: TestClient, jobs: InMemoryJobRepository, toolkit: AsyncToolkit
) -> None:
    first = earlier.post(URL, json=FIX).json()
    reversed_weights = [{**MEMBERS[0], "weight": 0.4}, {**MEMBERS[1], "weight": 0.6}]
    earlier.post(URL, json={"members": reversed_weights})
    earlier.post(URL, json=FIX)  # the same portfolio again is the first: it is not counted twice

    queued = earlier.post(JOB, json={"portfolio_id": first["id"]}).json()
    work(earlier, jobs, toolkit)
    verdict = earlier.get(f"/api/v1/jobs/{queued['id']}").json()["result"]
    plan = PortfolioIncubationOut.model_validate(first).to_plan()
    judged_at = datetime.fromisoformat(verdict["judged_at"])

    async def directly() -> Any:
        return await toolkit.portfolio_incubation(plan, since=FIXED, as_of=judged_at, family=2)

    assert earlier.portal is not None
    expected = earlier.portal.call(directly)
    assert queued["parameters"]["family"] == 2  # counted by the server when it was asked
    evidence = verdict["statistical"]
    assert evidence["family"] == 2
    assert evidence["required_psr"] == pytest.approx(family_psr(GATE.min_psr, 2))
    assert evidence["required_psr"] > evidence["min_psr"] == GATE.min_psr
    assert evidence["passes"] is expected.verdict.statistical.passes
    assert evidence["min_track_record"] == expected.verdict.statistical.min_track_record


def test_the_verdict_job_reports_its_stage(earlier: TestClient, toolkit: AsyncToolkit) -> None:
    class Recorded(Progress):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float | None, str | None]] = []

        def update(self, fraction: float | None = None, stage: str | None = None) -> None:
            super().update(fraction, stage)
            self.seen.append(self.snapshot())

    portfolio = PortfolioIncubationOut.model_validate(earlier.post(URL, json=FIX).json())
    progress = Recorded()
    parameters: dict[str, JsonValue] = {"portfolio": portfolio.model_dump(mode="json")}
    context = JobContext(
        parameters=parameters, toolkit=toolkit, settings=ApiSettings(), progress=progress, owner="o"
    )

    assert earlier.portal is not None
    found = earlier.portal.call(HANDLERS[PORTFOLIO_INCUBATION], context)

    assert progress.seen == [(0.0, "backtesting"), (1.0, "summarising")]
    assert isinstance(found, dict)
    assert [check["check"] for check in found["checks"]] == [str(c) for c in IncubationCheck]


def test_a_portfolio_fixed_after_the_last_bar_has_no_record_yet(
    toolkit: AsyncToolkit, core_settings: Settings, jobs: InMemoryJobRepository
) -> None:
    after = LAST.to_pydatetime().replace(tzinfo=UTC) + timedelta(days=1)
    store = InMemoryPortfolioIncubationStore(clock=lambda: after)

    with _app(toolkit, core_settings, jobs, store) as client:
        fixed = client.post(URL, json=FIX).json()
        job_id = client.post(JOB, json={"portfolio_id": fixed["id"]}).json()["id"]
        work(client, jobs, toolkit)
        job = client.get(f"/api/v1/jobs/{job_id}").json()

    assert job["status"] == "succeeded", job["error"]
    verdict = job["result"]
    assert (verdict["sessions"], verdict["value"], verdict["total_return"]) == (0, [], None)
    assert verdict["last_session"] is None
    assert [m["total_return"] for m in verdict["members"]] == [None, None]
    assert [m["last_bar"] for m in verdict["members"]] == [None, None]
    assert not verdict["incubated"]
    assert "statistical_edge" in verdict["missing"]


def test_judging_an_unknown_portfolio_queues_nothing(
    client: TestClient, jobs: InMemoryJobRepository
) -> None:
    response = client.post(JOB, json={"portfolio_id": str(uuid4())})

    assert response.status_code == 404
    assert not jobs.queue
    assert client.post(JOB, json={"portfolio_id": "nope"}).status_code == 422
    assert client.post(JOB, json={}).status_code == 422


def test_a_verdict_job_reads_back_with_its_portfolio(
    earlier: TestClient, jobs: InMemoryJobRepository
) -> None:
    fixed = earlier.post(URL, json=FIX).json()
    job_id = earlier.post(JOB, json={"portfolio_id": fixed["id"]}).json()["id"]

    read = earlier.get(f"/api/v1/jobs/{job_id}").json()

    assert read["kind"] == "portfolio_incubation"
    assert read["parameters"]["portfolio"]["id"] == fixed["id"]
    assert UUID(read["id"]) == jobs.queue[0][1]
