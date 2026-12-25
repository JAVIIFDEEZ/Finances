"""What the database itself guarantees, checked on a real PostgreSQL.

The application connects with a role that is neither superuser nor owner of the tables, as
it should in production; ``owner`` is the role that ran the migrations.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pandas as pd
import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

from investinglab.analytics.direction import Call, Verdict
from investinglab.analytics.search import STRATEGIES, SearchDirection
from investinglab.domain.incubation import IncubationPlan
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan, PortfolioMember
from investinglab.domain.predictions import PredictionRecord, Resolution, Status
from investinglab.domain.time import Frequency
from investinglab.ports import (
    NOT_WATCH_PARAMETERS,
    PortfolioSpec,
    RepositoryUnavailableError,
    verify_chain,
)
from investinglab_api.persistence import (
    Database,
    DatabaseStatus,
    SqlAuditLog,
    SqlIncubationStore,
    SqlPortfolioIncubationStore,
    SqlPortfolioRepository,
    SqlPredictionStore,
    SqlSearchRegistry,
)
from investinglab_api.persistence.ddl import OWNER_SETTING
from investinglab_api.persistence.migrate import (
    alembic_config,
    compared,
    current_revision,
    head_revision,
    upgrade,
)
from investinglab_api.persistence.models import (
    GLOBAL_TABLES,
    WATCH_LEFT_OUT,
    Base,
    IncubationRow,
    LaboratorySearchRow,
    LaboratoryStrategyRow,
    LaboratoryWatchRow,
    Owned,
    SourceHeartbeatRow,
)
from investinglab_api.persistence.portfolios import name_taken
from investinglab_api.persistence.queue import pending_schema_migrations

pytestmark = pytest.mark.integration

INSUFFICIENT_PRIVILEGE = "42501"
SPEC = PortfolioSpec(name="Core", weights=(("AAA.MC", 1.0),))


def psycopg_url(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def sqlstate(error: pytest.ExceptionInfo[DBAPIError]) -> str | None:
    return getattr(error.value.orig, "sqlstate", None)


# ── Schema ─────────────────────────────────────────────────────────────────


def test_the_models_match_the_migrated_schema(postgres: dict[str, str]) -> None:
    """Like ``makemigrations --check``: a model change without its migration fails here."""
    engine = create_engine(postgres["owner"])
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"compare_type": True, "include_name": compared}
            )
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()
    assert current_revision(postgres["owner"]) == head_revision()


def test_the_queue_schema_is_the_installed_procrastinates() -> None:
    """A Procrastinate with schema changes needs a migration that applies them (queue.py)."""
    assert pending_schema_migrations() == [], (
        "Procrastinate's schema moved past our migrations: add one that runs these files"
    )


def test_every_table_has_an_owner_or_is_declared_global() -> None:
    owned = {
        table.name
        for table in Base.metadata.tables.values()
        if any(
            mapper.local_table is table and issubclass(mapper.class_, Owned)
            for mapper in Base.registry.mappers
        )
    }
    tables = set(Base.metadata.tables)

    assert owned | GLOBAL_TABLES == tables
    assert not owned & GLOBAL_TABLES
    for name in owned:
        assert not Base.metadata.tables[name].c.owner_id.nullable


def test_every_owned_table_has_forced_row_level_security(postgres: dict[str, str]) -> None:
    owned = sorted(set(Base.metadata.tables) - GLOBAL_TABLES)
    with psycopg.connect(psycopg_url(postgres["owner"])) as connection:
        flags = {
            name: (enabled, forced)
            for name, enabled, forced in connection.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = ANY(%s)",
                (owned,),
            )
        }
        policies = {
            name: (using, check)
            for name, using, check in connection.execute(
                "SELECT tablename, qual, with_check FROM pg_policies WHERE tablename = ANY(%s)",
                (owned,),
            )
        }

    assert flags == dict.fromkeys(owned, (True, True))
    for name in owned:
        using, check = policies[name]
        assert OWNER_SETTING in using
        assert OWNER_SETTING in check


def test_migrations_go_down_and_up_again(postgres: dict[str, str]) -> None:
    server = make_url(postgres["owner"])
    name = f"investinglab_migrations_{uuid4().hex[:8]}"
    admin = psycopg_url(postgres["owner"])
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{name}"')
    url = server.set(database=name).render_as_string(hide_password=False)
    try:
        assert current_revision(url) is None
        upgrade(url)
        assert current_revision(url) == head_revision()
        command.downgrade(alembic_config(url), "base")
        assert current_revision(url) is None
        upgrade(url)
        assert current_revision(url) == head_revision()
    finally:
        with psycopg.connect(admin, autocommit=True) as connection:
            connection.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


# ── Owner isolation, enforced by the database ──────────────────────────────


async def test_the_database_hides_other_owners_even_from_an_unfiltered_query(
    database: Database,
) -> None:
    portfolios = SqlPortfolioRepository(database)
    ana, bea = f"ana-{uuid4().hex[:8]}", f"bea-{uuid4().hex[:8]}"
    await portfolios.add(ana, SPEC)
    await portfolios.add(bea, SPEC)
    everything = text("SELECT owner_id FROM portfolios")  # a query that forgot its filter

    async with database.transaction(ana) as session:
        seen_by_ana = set((await session.scalars(everything)).all())
    async with database.transaction() as session:
        seen_by_nobody = (await session.scalars(everything)).all()

    assert seen_by_ana == {ana}
    assert seen_by_nobody == []


async def test_the_database_refuses_rows_for_another_owner(database: Database) -> None:
    ana, bea = f"ana-{uuid4().hex[:8]}", f"bea-{uuid4().hex[:8]}"
    insert = text(
        "INSERT INTO portfolios (id, owner_id, name, definition, version, created_at, updated_at) "
        "VALUES (:id, :owner, 'Forged', '{}', 1, now(), now())"
    )

    with pytest.raises(DBAPIError) as as_other:
        async with database.transaction(ana) as session:
            await session.execute(insert, {"id": uuid4(), "owner": bea})
    with pytest.raises(DBAPIError) as as_nobody:
        async with database.transaction() as session:
            await session.execute(insert, {"id": uuid4(), "owner": bea})

    assert sqlstate(as_other) == INSUFFICIENT_PRIVILEGE
    assert sqlstate(as_nobody) == INSUFFICIENT_PRIVILEGE


async def test_the_owner_setting_ends_with_its_transaction(database: Database) -> None:
    owner = f"ana-{uuid4().hex[:8]}"
    setting = text(f"SELECT current_setting('{OWNER_SETTING}', true)")

    async with database.transaction(owner) as session:
        inside = await session.scalar(setting)
    async with database.transaction() as session:  # the same pooled connection
        after = await session.scalar(setting)

    assert inside == owner
    assert not after


# ── Append-only log ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET payload = '{}' WHERE stream = :stream",
        "DELETE FROM audit_log WHERE stream = :stream",
        "TRUNCATE audit_log",
    ],
    ids=["update", "delete", "truncate"],
)
@pytest.mark.parametrize("role", ["app", "owner"])
async def test_nobody_can_change_the_audit_log(
    postgres: dict[str, str], statement: str, role: str
) -> None:
    """Not the application, and not even the role that owns the table."""
    stream = f"immutable-{uuid4().hex[:8]}"
    database = Database(postgres[role])
    try:
        log = SqlAuditLog(database)
        entry = await log.append(stream, "test", {"n": 1})

        with pytest.raises(DBAPIError) as refused:
            async with database.transaction() as session:
                await session.execute(text(statement), {"stream": stream})

        assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE
        assert await log.read(stream) == [entry]
    finally:
        await database.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE prediction_calls SET close = 1 WHERE owner_id = :owner",
        "DELETE FROM prediction_calls WHERE owner_id = :owner",
        "UPDATE prediction_outcomes SET revised = true WHERE owner_id = :owner",
        "DELETE FROM prediction_outcomes WHERE owner_id = :owner",
        "TRUNCATE prediction_calls, prediction_outcomes",
    ],
    ids=["update-call", "delete-call", "update-outcome", "delete-outcome", "truncate"],
)
@pytest.mark.parametrize("role", ["app", "owner"])
async def test_nobody_can_change_a_call_or_its_outcome(
    postgres: dict[str, str], statement: str, role: str
) -> None:
    """A call is the evidence of what was said before the outcome was known (ADR-0071)."""
    owner = f"owner-{uuid4().hex[:8]}"
    call = PredictionRecord(
        symbol="BTCUSDT",
        frequency=Frequency.HOUR_1,
        horizon=5,
        bar=pd.Timestamp("2026-10-01 10:00", tz="UTC"),
        close=100.0,
        call=Call.UP,
        probability=0.6,
        verdict=Verdict.WEAK,
        promised=0.55,
        made_at=datetime(2026, 10, 1, 11, 5, tzinfo=UTC),
        continuous=True,
    )
    database = Database(postgres[role])
    try:
        store = SqlPredictionStore(database)
        stored, _ = await store.record(owner, call)
        await store.settle(owner, stored.id, Resolution(Status.LOST))

        with pytest.raises(DBAPIError) as refused:
            async with database.transaction(owner) as session:
                await session.execute(text(statement), {"owner": owner})

        assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE
        assert await store.history(owner) == ((stored, Resolution(Status.LOST)),)
    finally:
        await database.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE incubations SET fixed_at = now() - interval '1 year' WHERE owner_id = :owner",
        "UPDATE incubations SET min_days = 1 WHERE owner_id = :owner",
        "DELETE FROM incubations WHERE owner_id = :owner",
        "TRUNCATE incubations",
    ],
    ids=["backdate", "loosen", "delete", "truncate"],
)
@pytest.mark.parametrize("role", ["app", "owner"])
async def test_nobody_can_change_an_incubation(
    postgres: dict[str, str], statement: str, role: str
) -> None:
    """An incubation is the evidence of when a strategy was fixed (ADR-0075)."""
    owner = f"owner-{uuid4().hex[:8]}"
    database = Database(postgres[role])
    try:
        store = SqlIncubationStore(database)
        stored, _ = await store.fix(owner, IncubationPlan("BTC/USDT", STRATEGIES["ema_trend"].spec))

        with pytest.raises(DBAPIError) as refused:
            async with database.transaction(owner) as session:
                await session.execute(text(statement), {"owner": owner})

        assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE
        assert await store.list(owner) == (stored,)
    finally:
        await database.dispose()


@pytest.mark.parametrize(
    "looser",
    [
        {"min_days": 13.5},
        {"min_trades": 4},
        {"min_psr": 0.9},
        {"benchmark_sharpe": -0.5},
        {"decay_min_trades": 6},
        {"max_drawdown": 0.25},
        {"max_loss": 0.2},
        {"min_days": float("nan")},
        {"initial_capital": float("inf")},
        {"strategy_hash": "not-a-hash"},
    ],
    ids=lambda looser: next(iter(looser)),
)
async def test_the_database_refuses_an_incubation_that_asks_less(
    database: Database, looser: dict[str, object]
) -> None:
    """Below CryptoWorld's gate is no gate, whoever writes the row."""
    owner = f"owner-{uuid4().hex[:8]}"
    spec = STRATEGIES["ema_trend"].spec
    row: dict[str, object] = {
        "id": uuid4(),
        "owner_id": owner,
        "symbol": "BTC/USDT",
        "frequency": Frequency.DAY_1.value,
        "strategy": spec.to_dict(),
        "strategy_hash": spec.definition_hash,
        "initial_capital": 10_000.0,
        "min_days": 14.0,
        "min_trades": 5,
        "require_profitable": False,
        "min_psr": 0.95,
        "benchmark_sharpe": 0.0,
        "decay_min_trades": 5,
        "max_drawdown": 0.2,
        "max_loss": 0.1,
        "fixed_at": datetime.now(UTC),
    }

    with pytest.raises(IntegrityError):
        async with database.transaction(owner) as session:
            await session.execute(insert(IncubationRow).values(**{**row, **looser}))
    async with database.transaction(owner) as session:
        await session.execute(insert(IncubationRow).values(**row))  # the floor itself is legal


EMA, RSI, SMA = (
    STRATEGIES[name].spec.definition_hash for name in ("ema_trend", "rsi_reversal", "sma_crossover")
)
SEARCH = SearchRecord(
    symbol="BTC/USDT",
    frequency=Frequency.DAY_1,
    start=pd.Timestamp("2020-01-01"),
    end=pd.Timestamp("2024-12-31"),
    holdout_start=pd.Timestamp("2024-01-01"),
    preset="fast",
    seed=42,
    direction=SearchDirection.LONG,
    tried=180,
    prior_tried=0,
    refused=3,
    gated=2,
    finalists=(EMA,),
    strategies=(
        KeptStrategy(
            strategy=STRATEGIES["ema_trend"].spec,
            standing=Standing.VALIDATED,
            fitness=0.5,
            score=80,
            holdout_sharpe=1.1,
            holdout_return=0.07,
            holdout_trades=6,
        ),
    ),
)


@pytest.mark.parametrize(
    "statement",
    [
        (
            "UPDATE portfolio_incubations SET fixed_at = now() - interval '1 year' "
            "WHERE owner_id = :owner"
        ),
        "UPDATE portfolio_incubations SET members = members WHERE owner_id = :owner",
        "UPDATE portfolio_incubations SET min_psr = 0.95 WHERE owner_id = :owner",
        "DELETE FROM portfolio_incubations WHERE owner_id = :owner",
        "TRUNCATE portfolio_incubations",
    ],
    ids=["backdate", "reweigh", "loosen", "delete", "truncate"],
)
@pytest.mark.parametrize("role", ["app", "owner"])
async def test_nobody_can_change_a_portfolio_incubation(
    postgres: dict[str, str], statement: str, role: str
) -> None:
    """A portfolio incubation is the evidence of when a portfolio was fixed (ADR-0090)."""
    owner = f"owner-{uuid4().hex[:8]}"
    database = Database(postgres[role])
    try:
        store = SqlPortfolioIncubationStore(database)
        plan = PortfolioIncubationPlan(
            members=(
                PortfolioMember("BTC/USDT", STRATEGIES["ema_trend"].spec, 0.5),
                PortfolioMember("SAN.MC", STRATEGIES["ema_trend"].spec, 0.5),
            )
        )
        stored, _ = await store.fix(owner, plan)

        with pytest.raises(DBAPIError) as refused:
            async with database.transaction(owner) as session:
                await session.execute(text(statement), {"owner": owner})

        assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE
        assert await store.list(owner) == (stored,)
    finally:
        await database.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE laboratory_searches SET tried = 0 WHERE owner_id = :owner",
        "DELETE FROM laboratory_searches WHERE owner_id = :owner",
        "UPDATE laboratory_strategies SET holdout_sharpe = 3.0 WHERE owner_id = :owner",
        "DELETE FROM laboratory_strategies WHERE owner_id = :owner",
        "TRUNCATE laboratory_searches, laboratory_strategies",
    ],
    ids=["undercount", "delete", "flatter-strategy", "forget-strategy", "truncate"],
)
@pytest.mark.parametrize("role", ["app", "owner"])
async def test_nobody_can_forget_a_search(
    postgres: dict[str, str], statement: str, role: str
) -> None:
    """A search forgotten would hide its trials from the next one (ADR-0076)."""
    owner = f"owner-{uuid4().hex[:8]}"
    database = Database(postgres[role])
    try:
        registry = SqlSearchRegistry(database)
        stored = await registry.record(owner, SEARCH)

        with pytest.raises(DBAPIError) as refused:
            async with database.transaction(owner) as session:
                await session.execute(text(statement), {"owner": owner})

        assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE
        assert await registry.list(owner) == (stored,)
        assert await registry.tried(owner, "BTC/USDT", Frequency.DAY_1) == SEARCH.tried
        assert [s.kept for s in await registry.strategies(owner)] == list(SEARCH.strategies)
    finally:
        await database.dispose()


@pytest.mark.parametrize(
    "wrong",
    [
        {"tried": -1},
        {"prior_tried": -1},
        {"seed": -1},
        {"direction": "sideways"},
        {"holdout_bar": datetime(2025, 6, 1)},  # noqa: DTZ001 - bar labels are naive UTC
        {"finalists": ["not-a-hash"]},
        {"finalists": [EMA, RSI, SMA]},
        {"preset": ""},
    ],
    ids=["tried", "prior", "seed", "direction", "holdout", "hash", "more-than-gated", "preset"],
)
async def test_the_database_refuses_a_search_that_cannot_be(
    database: Database, wrong: dict[str, object]
) -> None:
    owner = f"owner-{uuid4().hex[:8]}"
    row: dict[str, object] = {
        "id": uuid4(),
        "owner_id": owner,
        "symbol": "BTC/USDT",
        "frequency": Frequency.DAY_1.value,
        "first_bar": datetime(2020, 1, 1),  # noqa: DTZ001
        "holdout_bar": datetime(2024, 1, 1),  # noqa: DTZ001
        "last_bar": datetime(2024, 12, 31),  # noqa: DTZ001
        "preset": "fast",
        "seed": 42,
        "direction": "long",
        "tried": 180,
        "prior_tried": 0,
        "refused": 3,
        "gated": 2,
        "finalists": [EMA, RSI],
        "recorded_at": datetime.now(UTC),
    }

    with pytest.raises(IntegrityError):
        async with database.transaction(owner) as session:
            await session.execute(insert(LaboratorySearchRow).values(**{**row, **wrong}))
    async with database.transaction(owner) as session:
        await session.execute(insert(LaboratorySearchRow).values(**row))


@pytest.mark.parametrize(
    "wrong",
    [
        {"rank": -1},
        {"definition_hash": "not-a-hash"},
        {"definition": []},
        {"standing": "rejected"},
        {"score": 101},
        {"fitness": float("nan")},
        {"holdout_sharpe": float("inf")},
        {"holdout_return": -1.5},
        {"holdout_trades": -1},
        {"holdout_trades": 0},  # a Sharpe ratio without trades
        {"holdout_sharpe": -0.2},  # validated on a losing holdout
        {"standing": "candidate"},  # a candidate that earned
    ],
    ids=[
        "rank",
        "hash",
        "definition",
        "rejected",
        "score",
        "fitness",
        "sharpe",
        "return",
        "trades",
        "sharpe-without-trades",
        "validated-losing",
        "candidate-earning",
    ],
)
async def test_the_database_refuses_a_strategy_that_cannot_be(
    database: Database, wrong: dict[str, object]
) -> None:
    owner = f"owner-{uuid4().hex[:8]}"
    stored = await SqlSearchRegistry(database).record(owner, replace(SEARCH, strategies=()))
    row: dict[str, object] = {
        "search_id": stored.id,
        "owner_id": owner,
        "rank": 0,
        "definition_hash": EMA,
        "definition": STRATEGIES["ema_trend"].spec.to_dict(),
        "standing": "validated",
        "fitness": 0.5,
        "score": 80,
        "holdout_sharpe": 1.1,
        "holdout_return": 0.07,
        "holdout_trades": 6,
    }

    with pytest.raises(IntegrityError):
        async with database.transaction(owner) as session:
            await session.execute(insert(LaboratoryStrategyRow).values(**{**row, **wrong}))
    async with database.transaction(owner) as session:
        await session.execute(insert(LaboratoryStrategyRow).values(**row))


async def test_a_strategy_belongs_to_a_search_of_its_owner(database: Database) -> None:
    owner = f"owner-{uuid4().hex[:8]}"
    stranger = f"owner-{uuid4().hex[:8]}"
    stored = await SqlSearchRegistry(database).record(owner, replace(SEARCH, strategies=()))
    row = {
        "search_id": stored.id,
        "owner_id": stranger,
        "rank": 0,
        "definition_hash": EMA,
        "definition": STRATEGIES["ema_trend"].spec.to_dict(),
        "standing": "validated",
        "fitness": 0.5,
        "score": 80,
        "holdout_sharpe": 1.1,
        "holdout_return": 0.07,
        "holdout_trades": 6,
    }

    with pytest.raises(IntegrityError):
        async with database.transaction(stranger) as session:
            await session.execute(insert(LaboratoryStrategyRow).values(**row))


def _watch_row(owner: str, **changes: object) -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "id": uuid4(),
        "owner_id": owner,
        "symbol": "ITX.MC",
        "frequency": Frequency.DAY_1.value,
        "parameters": {"preset": "fast"},
        "created_at": now,
        "updated_at": now,
        "next_night": now,
        "nights": 0,
        "skipped": 0,
        **changes,
    }


@pytest.mark.parametrize(
    "wrong",
    [
        {"parameters": {"preset": "fast", "seed": 7}},
        {"parameters": {"symbol": "ETH/USDT"}},
        {"parameters": {"end": "2024-12-31"}},
        {"parameters": ["fast"]},
        {"nights": -1},
        {"skipped": -1},
        {"last_night": datetime(2026, 1, 1, tzinfo=UTC)},
        {"last_night": datetime(2026, 1, 1, tzinfo=UTC), "last_job_id": uuid4()},
        {"nights": 1},
        {"symbol": ""},
    ],
    ids=[
        "seed",
        "symbol",
        "dates",
        "not-an-object",
        "nights",
        "skipped",
        "night-without-job",
        "night-without-count",
        "count-without-night",
        "symbol-empty",
    ],
)
async def test_the_database_refuses_a_watch_that_cannot_be(
    database: Database, wrong: dict[str, object]
) -> None:
    owner = f"owner-{uuid4().hex[:8]}"

    with pytest.raises(IntegrityError):
        async with database.transaction(owner) as session:
            await session.execute(insert(LaboratoryWatchRow).values(**_watch_row(owner, **wrong)))
    async with database.transaction(owner) as session:
        await session.execute(insert(LaboratoryWatchRow).values(**_watch_row(owner)))
        ran = {"last_night": datetime.now(UTC), "last_job_id": uuid4(), "nights": 1}
        await session.execute(
            insert(LaboratoryWatchRow).values(**_watch_row(owner, symbol="SAN.MC", **ran))
        )


def test_the_table_leaves_out_what_the_core_leaves_out() -> None:
    assert frozenset(WATCH_LEFT_OUT) == NOT_WATCH_PARAMETERS
    assert list(WATCH_LEFT_OUT) == sorted(WATCH_LEFT_OUT)  # as migration 0007 writes them


async def test_a_market_is_watched_once_per_frequency(database: Database) -> None:
    owner = f"owner-{uuid4().hex[:8]}"
    async with database.transaction(owner) as session:
        await session.execute(insert(LaboratoryWatchRow).values(**_watch_row(owner)))
        await session.execute(
            insert(LaboratoryWatchRow).values(**_watch_row(owner, frequency="1h"))
        )

    with pytest.raises(IntegrityError):
        async with database.transaction(owner) as session:
            await session.execute(insert(LaboratoryWatchRow).values(**_watch_row(owner)))


async def test_the_log_chains_entries_and_reads_them_back(database: Database) -> None:
    log = SqlAuditLog(database)
    stream = f"chain-{uuid4().hex[:8]}"

    first = await log.append(stream, "a", {"amount": 1.5, "tags": ["x", "ñ"], "none": None})
    second = await log.append(stream, "b", {"n": 2}, owner_id="ana")

    assert await log.read(stream) == [first, second]
    assert second.previous_hash == first.hash
    assert first.details == {"amount": 1.5, "tags": ["x", "ñ"], "none": None}
    assert [e.sequence for e in await log.read(stream, after=1)] == [2]
    report = await log.verify(stream)
    assert (report.intact, report.entries, report.head) == (True, 2, second.hash)
    assert (await log.verify(f"empty-{uuid4().hex[:8]}")).entries == 0


async def test_concurrent_writers_never_fork_the_chain(database: Database) -> None:
    log = SqlAuditLog(database)
    stream = f"race-{uuid4().hex[:8]}"

    await asyncio.gather(*(log.append(stream, "tick", {"n": n}) for n in range(25)))

    entries = await log.read(stream)
    assert [e.sequence for e in entries] == list(range(1, 26))
    assert sorted(e.details["n"] for e in entries) == list(range(25))  # type: ignore[type-var]
    assert (await log.verify(stream)).intact


async def test_a_rewrite_behind_the_triggers_is_still_detected(postgres: dict[str, str]) -> None:
    """Whoever controls the database can disable the triggers; the chain then tells."""
    database = Database(postgres["app"])
    stream = f"tampered-{uuid4().hex[:8]}"
    try:
        log = SqlAuditLog(database)
        for number in range(3):
            await log.append(stream, "test", {"n": number})
        with psycopg.connect(psycopg_url(postgres["owner"]), autocommit=True) as superuser:
            superuser.execute("ALTER TABLE audit_log DISABLE TRIGGER USER")
            try:
                superuser.execute(
                    "UPDATE audit_log SET payload = %s WHERE stream = %s AND sequence = 2",
                    ('{"n":99}', stream),
                )
            finally:
                superuser.execute("ALTER TABLE audit_log ENABLE TRIGGER USER")

        report = await log.verify(stream)

        assert (report.intact, report.broken_at, report.entries) == (False, 2, 1)
        assert "content" in (report.reason or "")
    finally:
        await database.dispose()


async def test_a_refused_change_writes_nothing_to_the_log(database: Database) -> None:
    portfolios = SqlPortfolioRepository(database)
    log = SqlAuditLog(database)
    owner = f"ana-{uuid4().hex[:8]}"
    saved = await portfolios.add(owner, SPEC)
    before = [e for e in await log.read("portfolios", limit=100_000) if e.owner_id == owner]

    with pytest.raises(Exception, match="version"):
        await portfolios.replace(owner, saved.id, replace(SPEC, name="Late"), expected_version=7)

    after = [e for e in await log.read("portfolios", limit=100_000) if e.owner_id == owner]
    assert after == before
    assert verify_chain("portfolios", await log.read("portfolios", limit=100_000)).intact


# ── Health ─────────────────────────────────────────────────────────────────


async def test_the_status_tells_ready_from_unmigrated_from_unreachable(
    postgres: dict[str, str], database: Database
) -> None:
    server = make_url(postgres["owner"])
    unmigrated = Database(server.set(database="postgres").render_as_string(hide_password=False))
    unreachable = Database(server.set(port=1).render_as_string(hide_password=False))
    try:
        assert await database.status() is DatabaseStatus.OK
        assert await unmigrated.status() is DatabaseStatus.MIGRATIONS_PENDING
        assert await unreachable.status() is DatabaseStatus.UNAVAILABLE
        with pytest.raises(RepositoryUnavailableError):
            await SqlPortfolioRepository(unreachable).list("anyone")
    finally:
        await unmigrated.dispose()
        await unreachable.dispose()


async def test_live_workers_are_those_with_a_recent_heartbeat(
    postgres: dict[str, str], database: Database
) -> None:
    server = make_url(postgres["owner"])
    unmigrated = Database(server.set(database="postgres").render_as_string(hide_password=False))
    before = await database.live_workers()
    async with database.transaction() as session:
        added = await session.scalars(
            text(
                "INSERT INTO procrastinate_workers (last_heartbeat) "
                "VALUES (now()), (now() - interval '1 minute') RETURNING id"
            )
        )
        workers = list(added)
    try:
        assert before is not None
        assert await database.live_workers() == before + 1  # the silent one is not counted
        assert await unmigrated.live_workers() is None
    finally:
        async with database.transaction() as session:
            await session.execute(
                text("DELETE FROM procrastinate_workers WHERE id = ANY(:ids)"), {"ids": workers}
            )
        await unmigrated.dispose()


# ── Source heartbeats ──────────────────────────────────────────────────────


CHECKED = datetime(2026, 11, 23, 9, 15, tzinfo=UTC)


@pytest.mark.parametrize(
    "changes",
    [
        {"provider": ""},
        {"latency_seconds": -0.1},
        {"ok": False, "last_ok_at": None, "failures": 1},
        {"error": "boom"},
        {"ok": False, "error": "boom", "last_ok_at": None, "failures": 1},
        {"last_ok_at": None},
        {"failures": 2},
        {"ok": False, "error": "boom", "latest_at": None, "last_ok_at": None, "failures": -1},
    ],
    ids=[
        "no-name",
        "negative-latency",
        "failed-without-error",
        "answered-with-error",
        "failed-with-latest",
        "answered-not-then",
        "answered-with-failures",
        "negative-failures",
    ],
)
async def test_the_database_refuses_a_heartbeat_that_contradicts_itself(
    database: Database, changes: dict[str, object]
) -> None:
    answered: dict[str, object] = {
        "provider": f"source-{uuid4().hex[:8]}",
        "checked_at": CHECKED,
        "ok": True,
        "latency_seconds": 0.1,
        "latest_at": CHECKED - timedelta(days=1),
        "error": None,
        "last_ok_at": CHECKED,
        "failures": 0,
    }
    async with database.transaction() as session:  # the reference row is accepted
        await session.execute(insert(SourceHeartbeatRow).values(answered))

    contradiction = insert(SourceHeartbeatRow).values(
        answered | {"provider": f"source-{uuid4().hex[:8]}"} | changes
    )
    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            await session.execute(contradiction)


async def test_the_application_never_forgets_a_source(database: Database) -> None:
    with pytest.raises(DBAPIError) as refused:
        async with database.transaction() as session:
            await session.execute(text("DELETE FROM source_heartbeats"))

    assert sqlstate(refused) == INSUFFICIENT_PRIVILEGE


def test_only_the_name_constraint_means_a_duplicate_name() -> None:
    """Any other integrity error is a bug to see, not a name conflict to explain."""
    other = IntegrityError("INSERT", {}, Exception("ck_portfolios_version_positive"))

    assert name_taken("Core", other) is other
