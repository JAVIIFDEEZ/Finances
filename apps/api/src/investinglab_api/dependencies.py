"""Shared request dependencies: the toolkit, the settings, the owner and the repositories."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, Request

from investinglab.domain.errors import DomainError
from investinglab.ports import (
    HeartbeatStore,
    IncubationStore,
    JobRepository,
    PortfolioIncubationStore,
    PortfolioRepository,
    PredictionStore,
    SearchRegistry,
    WatchStore,
)
from investinglab.toolkit import AsyncToolkit
from investinglab_api.settings import ApiSettings

if TYPE_CHECKING:
    from collections.abc import Sized

__all__ = [
    "ExpectedVersion",
    "HeartbeatsDep",
    "IncubationsDep",
    "JobsDep",
    "OwnerDep",
    "PersistenceNotConfiguredError",
    "PortfolioIncubationsDep",
    "PortfoliosDep",
    "PreconditionRequiredError",
    "PredictionsDep",
    "Principal",
    "SearchesDep",
    "SettingsDep",
    "ToolkitDep",
    "WatchesDep",
    "at_most",
    "get_heartbeats",
    "get_incubations",
    "get_jobs",
    "get_portfolio_incubations",
    "get_portfolios",
    "get_predictions",
    "get_principal",
    "get_searches",
    "get_settings",
    "get_toolkit",
    "get_watches",
]


class PersistenceNotConfiguredError(Exception):
    """The endpoint stores state and the API runs without a database."""


class PreconditionRequiredError(Exception):
    """A write came without the version of the record it means to change."""


@dataclass(frozen=True, slots=True)
class Principal:
    """Who a request acts for.

    Attributes:
        owner_id: Owner of everything the request reads and writes.
    """

    owner_id: str


def get_toolkit(request: Request) -> AsyncToolkit:
    """The toolkit wired at start-up (see :func:`investinglab_api.app.create_app`)."""
    toolkit: AsyncToolkit = request.app.state.toolkit
    return toolkit


def get_settings(request: Request) -> ApiSettings:
    """The settings the application was created with."""
    settings: ApiSettings = request.app.state.settings
    return settings


def get_principal(request: Request) -> Principal:
    """The owner the request acts for.

    Until authentication arrives (F7) that is the single local owner of the settings: the
    API must only listen on this machine.
    """
    settings: ApiSettings = request.app.state.settings
    return Principal(settings.local_owner)


def get_heartbeats(request: Request) -> HeartbeatStore:
    """Where the worker keeps the status of each data source.

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: HeartbeatStore | None = request.app.state.heartbeats
    if store is None:
        raise PersistenceNotConfiguredError
    return store


def get_jobs(request: Request) -> JobRepository:
    """The repository of background jobs, which is also how they reach the workers.

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    repository: JobRepository | None = request.app.state.jobs
    if repository is None:
        raise PersistenceNotConfiguredError
    return repository


def get_portfolios(request: Request) -> PortfolioRepository:
    """The repository of saved portfolios.

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    repository: PortfolioRepository | None = request.app.state.portfolios
    if repository is None:
        raise PersistenceNotConfiguredError
    return repository


def get_predictions(request: Request) -> PredictionStore:
    """The record of the direction model's calls and their outcomes (ADR-0071).

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: PredictionStore | None = request.app.state.predictions
    if store is None:
        raise PersistenceNotConfiguredError
    return store


def get_incubations(request: Request) -> IncubationStore:
    """The strategies that incubate, as they were fixed (ADR-0075).

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: IncubationStore | None = request.app.state.incubations
    if store is None:
        raise PersistenceNotConfiguredError
    return store


def get_portfolio_incubations(request: Request) -> PortfolioIncubationStore:
    """The portfolios that incubate, as they were fixed (ADR-0090).

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: PortfolioIncubationStore | None = request.app.state.portfolio_incubations
    if store is None:
        raise PersistenceNotConfiguredError
    return store


def get_searches(request: Request) -> SearchRegistry:
    """The Laboratory's searches, which count for the next search of their market (ADR-0076).

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: SearchRegistry | None = request.app.state.searches
    if store is None:
        raise PersistenceNotConfiguredError
    return store


def get_watches(request: Request) -> WatchStore:
    """The markets the Laboratory searches every night (ADR-0077).

    Raises:
        PersistenceNotConfiguredError: The API runs without a database.
    """
    store: WatchStore | None = request.app.state.watches
    if store is None:
        raise PersistenceNotConfiguredError
    return store


_ETAG = re.compile(r'"(\d{1,9})"')


def expected_version(
    if_match: Annotated[
        str | None,
        Header(description='Version the change applies to: the `ETag` last read (`"3"`).'),
    ] = None,
) -> int:
    """The version a write expects the record to be at (its ``If-Match`` header).

    Raises:
        PreconditionRequiredError: The header is missing.
        DomainError: The header is not an ``ETag`` of this API.
    """
    if if_match is None:
        raise PreconditionRequiredError
    match = _ETAG.fullmatch(if_match.strip())
    if match is None:
        raise DomainError(f'If-Match takes the ETag last read (like "3"), not {if_match!r}')
    return int(match.group(1))


ToolkitDep = Annotated[AsyncToolkit, Depends(get_toolkit)]
SettingsDep = Annotated[ApiSettings, Depends(get_settings)]
OwnerDep = Annotated[Principal, Depends(get_principal)]
PortfoliosDep = Annotated[PortfolioRepository, Depends(get_portfolios)]
JobsDep = Annotated[JobRepository, Depends(get_jobs)]
HeartbeatsDep = Annotated[HeartbeatStore, Depends(get_heartbeats)]
PredictionsDep = Annotated[PredictionStore, Depends(get_predictions)]
IncubationsDep = Annotated[IncubationStore, Depends(get_incubations)]
PortfolioIncubationsDep = Annotated[PortfolioIncubationStore, Depends(get_portfolio_incubations)]
SearchesDep = Annotated[SearchRegistry, Depends(get_searches)]
WatchesDep = Annotated[WatchStore, Depends(get_watches)]
ExpectedVersion = Annotated[int, Depends(expected_version)]


def at_most(items: Sized | int, limit: int, what: str) -> None:
    """Reject a request above one of the service limits.

    Raises:
        DomainError: Answered as an ``invalid-request`` problem.
    """
    count = items if isinstance(items, int) else len(items)
    if count > limit:
        raise DomainError(f"At most {limit} {what} per request, got {count}")
