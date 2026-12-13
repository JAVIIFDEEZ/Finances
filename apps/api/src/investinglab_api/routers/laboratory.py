"""The Laboratory's searches and the markets it searches every night (ADR-0076, ADR-0077).

A search is a background job (``POST /api/v1/jobs/laboratory``). Once it ends, the worker
records it, and the next search of the same symbol and frequency is deflated by its trials
too. Nothing here changes or removes a search: forgetting one would hide its trials.

A watched market is searched every night, with a new seed, as one more of those jobs.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from investinglab.domain.costs import cost_profile
from investinglab.domain.time import Frequency
from investinglab.ports import SEARCHES_LISTED
from investinglab_api import use_cases
from investinglab_api.dependencies import OwnerDep, SearchesDep, SettingsDep, WatchesDep
from investinglab_api.mappers import laboratory_searches_out, laboratory_watches_out, watch_out
from investinglab_api.routers import problems
from investinglab_api.schemas.laboratory import (
    LaboratorySearchesOut,
    LaboratoryWatchesOut,
    WatchIn,
    WatchOut,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/laboratory", tags=["laboratory"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
MAX_LISTED: Final = 500
"""The most searches one listing returns."""
NOT_WATCHED: Final = "The owner does not watch such a market."
ALREADY_WATCHED: Final[dict[int | str, dict[str, Any]]] = {
    200: {
        "model": WatchOut,
        "description": "The market was already watched: what it is searched with is replaced.",
    }
}


@router.get(
    "/searches",
    summary="List the Laboratory's searches",
    response_model=LaboratorySearchesOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def list_searches(
    owner: OwnerDep,
    store: SearchesDep,
    symbol: Annotated[
        str | None, Query(min_length=1, description="Only this market (`btc/usdt` is `BTC/USDT`).")
    ] = None,
    frequency: Annotated[Frequency | None, Query(description="Only this bar frequency.")] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_LISTED, description="How many searches, newest first.")
    ] = SEARCHES_LISTED,
) -> LaboratorySearchesOut:
    """The markets the owner has searched and their most recent searches.

    Each market (`families`) says how many searches it has and how many strategies they tried
    between them: its next search is deflated by them too.
    """
    families, searches = await use_cases.laboratory_searches(
        store, owner.owner_id, symbol=symbol, frequency=frequency, limit=limit
    )
    return laboratory_searches_out(families, searches)


@router.get(
    "/watches",
    summary="List the markets searched every night",
    response_model=LaboratoryWatchesOut,
    responses=problems(s503=NO_DATABASE),
)
async def list_watches(
    owner: OwnerDep, store: WatchesDep, settings: SettingsDep
) -> LaboratoryWatchesOut:
    """The markets the owner watches, the first watched first, and the time of their nights."""
    return laboratory_watches_out(await store.list(owner.owner_id), settings.nightly_at)


@router.post(
    "/watches",
    summary="Search a market every night",
    status_code=201,
    response_model=WatchOut,
    responses={**ALREADY_WATCHED, **problems(422, s503=NO_DATABASE)},
)
async def watch_market(  # noqa: PLR0917 - FastAPI injects them by name
    body: WatchIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    store: WatchesDep,
    settings: SettingsDep,
) -> WatchOut:
    """Have the Laboratory search a market every night, from the next one (ADR-0077).

    Each night queues an ordinary search (`POST /api/v1/jobs/laboratory`) with what is asked
    here, a new seed and the whole history, at `nightly_at` UTC; it is skipped while the
    search of the night before has not finished. Every night counts in the market's *N*, so
    its gate grows stricter night after night. The same symbol and frequency again answers
    `200`: what it is searched with is replaced, and its next night stays.
    """
    if body.profile is not None:
        cost_profile(body.profile)
    watch, created = await use_cases.watch_market(
        store, owner.owner_id, body, nightly_at=settings.nightly_at, now=datetime.now(UTC)
    )
    response.headers["Location"] = str(request.url_for("read_watch", watch_id=watch.id))
    if not created:
        response.status_code = 200
    return watch_out(watch)


@router.get(
    "/watches/{watch_id}",
    summary="Read a watched market",
    response_model=WatchOut,
    responses=problems(422, s404=NOT_WATCHED, s503=NO_DATABASE),
)
async def read_watch(watch_id: UUID, owner: OwnerDep, store: WatchesDep) -> WatchOut:
    """One watched market: what it is searched with, its next night and its last search."""
    return watch_out(await store.get(owner.owner_id, watch_id))


@router.delete(
    "/watches/{watch_id}",
    summary="Stop searching a market every night",
    status_code=204,
    responses=problems(422, s404=NOT_WATCHED, s503=NO_DATABASE),
)
async def stop_watching(watch_id: UUID, owner: OwnerDep, store: WatchesDep) -> None:
    """Stop watching: its next night finds nothing and ends. Its searches stay recorded."""
    await store.remove(owner.owner_id, watch_id)
