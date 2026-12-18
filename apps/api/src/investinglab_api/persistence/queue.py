"""The queue the workers take jobs from: Procrastinate on the same PostgreSQL (ADR-0046).

The ``jobs`` table is what each owner sees; Procrastinate's tables are how a worker learns
that there is something to run. Both live in the same database, so a job and its place in
the queue are written in one transaction
(:class:`~investinglab_api.persistence.jobs.SqlJobRepository`).

**Upgrading Procrastinate.** Its schema is created by migration 0002 from a copy of its SQL
(:data:`SCHEMA_VERSION`). A release whose ``sql/migrations`` folder has files after that
version needs a new Alembic migration that runs them, in order; a test fails until then.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Final

from sqlalchemy import make_url

from investinglab_api.persistence.models import QUEUE_PREFIX, is_queue_object

if TYPE_CHECKING:
    from uuid import UUID

    from procrastinate import App

__all__ = [
    "LONG_KINDS",
    "LONG_QUEUE",
    "PREDICTIONS",
    "QUEUE",
    "QUEUE_PREFIX",
    "REOPTIMIZE",
    "RESOLVE_PREDICTIONS",
    "RUN_JOB",
    "SCHEMA_VERSION",
    "WATCHES",
    "conninfo",
    "is_queue_object",
    "pending_schema_migrations",
    "queue_app",
    "queue_of",
    "retry_lock",
    "schema_sql",
    "watch_lock",
]

QUEUE: Final = "jobs"
"""Queue of the jobs owners submit."""

LONG_QUEUE: Final = "long-jobs"
"""Queue of the jobs owners submit that can take hours: a lane of the worker of their own."""

LONG_KINDS: Final = frozenset({"laboratory", "robustness", "retests", "parameter_space"})
"""Kinds of job that go to :data:`LONG_QUEUE`: the searches and the batteries of backtests,
from minutes to hours (the kinds are :mod:`investinglab_api.jobs`'; a test keeps them in step)."""

RUN_JOB: Final = "investinglab.run_job"
"""Task every job is run through; its arguments are the job and its owner, nothing else."""

PREDICTIONS: Final = "predictions"
"""Queue of the resolution of each owner's direction calls (ADR-0071)."""

RESOLVE_PREDICTIONS: Final = "investinglab.resolve_predictions"
"""Task that resolves one owner's due calls; its only argument is the owner."""

WATCHES: Final = "watches"
"""Queue of the nights of the markets the Laboratory watches (ADR-0077)."""

REOPTIMIZE: Final = "investinglab.reoptimize"
"""Task that runs one night of a watch; its arguments are the owner and the watch."""

SCHEMA_VERSION: Final = "03.11.00"
"""Last schema migration of Procrastinate that our migrations have applied."""

_SQL = Path(__file__).parent / "migrations" / "sql"


def conninfo(url: str) -> str:
    """The libpq form of a SQLAlchemy URL (``postgresql+psycopg://`` → ``postgresql://``)."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def queue_of(kind: str) -> str:
    """The queue a job of ``kind`` waits in: the long lane's or the short one's."""
    return LONG_QUEUE if kind in LONG_KINDS else QUEUE


def retry_lock(owner: str) -> str:
    """Queueing lock of an owner's retry: at most one waits in the queue at a time.

    Only retries take a lock. Procrastinate does not start a job while an earlier one with
    its lock waits, even one scheduled for days later: a lock on every resolution would hold
    an hourly call behind a daily one.
    """
    return f"{RESOLVE_PREDICTIONS}:retry:{owner}"


def watch_lock(watch: UUID) -> str:
    """Queueing lock of a watch's next night: at most one waits in the queue at a time."""
    return f"{REOPTIMIZE}:{watch}"


def queue_app(url: str) -> App:
    """Procrastinate's application on the database at ``url``.

    Building it opens nothing: the API only defers jobs on its own transaction's connection,
    and the worker opens the connection pool when it starts. Procrastinate is imported here,
    not with the module, so that migrating the database does not load it.
    """
    from procrastinate import App, PsycopgConnector  # noqa: PLC0415 - see above

    return App(connector=PsycopgConnector(conninfo=conninfo(url)))


def schema_sql(version: str = SCHEMA_VERSION) -> str:
    """The SQL that creates Procrastinate's schema at ``version`` (copied, never edited)."""
    return (_SQL / f"procrastinate_{version}.sql").read_text(encoding="utf-8")


def pending_schema_migrations() -> list[str]:
    """Schema migrations of the installed Procrastinate newer than :data:`SCHEMA_VERSION`."""
    folder = resources.files("procrastinate.sql") / "migrations"
    return sorted(
        entry.name
        for entry in folder.iterdir()
        if entry.name.endswith(".sql") and entry.name[:8] > SCHEMA_VERSION
    )
