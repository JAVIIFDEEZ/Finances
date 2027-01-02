"""The Laboratory's searches and the markets it searches every night (ADR-0076, ADR-0077).

A search is a background job (``POST /api/v1/jobs/laboratory``). Once it ends, the worker
records it, and the next search of the same symbol and frequency is deflated by its trials
too. Nothing here changes or removes a search: forgetting one would hide its trials.

The strategies a search kept are recorded with it, as they were judged (ADR-0087): they can be
read back from every market, and none of their figures changes afterwards.

A watched market is searched every night, with a new seed, as one more of those jobs.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Path, Query, Request, Response

from investinglab.domain.champions import MAX_MEMBERS
from investinglab.domain.costs import cost_profile
from investinglab.domain.time import Frequency
from investinglab.ports import SEARCHES_LISTED, STRATEGIES_LISTED
from investinglab_api import use_cases
from investinglab_api.dependencies import (
    IncubationsDep,
    OwnerDep,
    SearchesDep,
    SettingsDep,
    ToolkitDep,
    WatchesDep,
)
from investinglab_api.mappers import (
    champion_portfolio_out,
    dossier_out,
    laboratory_searches_out,
    laboratory_watches_out,
    saved_strategies_out,
    saved_strategy_out,
    watch_out,
)
from investinglab_api.routers import problems
from investinglab_api.schemas.laboratory import (
    ChampionPortfolioOut,
    DossierOut,
    LaboratorySearchesOut,
    LaboratoryWatchesOut,
    SavedStrategiesOut,
    SavedStrategyOut,
    WatchIn,
    WatchOut,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/laboratory", tags=["laboratory"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
MAX_LISTED: Final = 500
"""The most searches one listing returns."""
NOT_WATCHED: Final = "The owner does not watch such a market."
NOT_KEPT: Final = "None of the owner's searches kept such a strategy."
HASH: Final = r"^[0-9a-f]{12}$"
PICK: Final = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}:[0-9a-f]{12}$"
)
"""A saved strategy picked for the champion portfolio: ``search_id:definition_hash``."""
"""A strategy's ``definition_hash``: twelve lowercase hexadecimal digits (ADR-0050)."""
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
    "/strategies",
    summary="List the strategies the Laboratory's searches kept",
    response_model=SavedStrategiesOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def list_strategies(
    owner: OwnerDep,
    store: SearchesDep,
    symbol: Annotated[
        str | None, Query(min_length=1, description="Only this market (`btc/usdt` is `BTC/USDT`).")
    ] = None,
    frequency: Annotated[Frequency | None, Query(description="Only this bar frequency.")] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_LISTED, description="How many strategies.")
    ] = STRATEGIES_LISTED,
) -> SavedStrategiesOut:
    """The strategies the owner's searches kept: newest search first, each from its best.

    Each one comes with what it was judged on the day it was found (ADR-0087): its standing,
    its score in the search, its robustness score and its holdout. None of them is a
    recommendation; trying one again gives new figures, which do not replace these.
    """
    found = await store.strategies(owner.owner_id, symbol=symbol, frequency=frequency, limit=limit)
    return saved_strategies_out(found)


@router.get(
    "/strategies/{search_id}/{definition_hash}",
    summary="Read a strategy a search kept",
    response_model=SavedStrategyOut,
    responses=problems(422, s404=NOT_KEPT, s503=NO_DATABASE),
)
async def read_strategy(
    search_id: UUID,
    definition_hash: Annotated[str, Path(pattern=HASH, description="Its `definition_hash`.")],
    owner: OwnerDep,
    store: SearchesDep,
) -> SavedStrategyOut:
    """One strategy a search kept, with its definition and what it was judged on."""
    return saved_strategy_out(await store.strategy(owner.owner_id, search_id, definition_hash))


@router.get(
    "/strategies/{search_id}/{definition_hash}/dossier",
    summary="Read a saved strategy's dossier",
    response_model=DossierOut,
    responses=problems(422, 503, 504, s404=NOT_KEPT),
)
async def read_dossier(
    search_id: UUID,
    definition_hash: Annotated[str, Path(pattern=HASH, description="Its `definition_hash`.")],
    *,
    owner: OwnerDep,
    store: SearchesDep,
    incubations: IncubationsDep,
    toolkit: ToolkitDep,
) -> DossierOut:
    """What a saved strategy was judged on, measured again, and what it did since (ADR-0088).

    The bars are downloaded afresh from its search's first, with its market's costs. It is
    backtested on its search's bars, on its holdout as the Laboratory measured it (whether
    the figures kept are reproduced) and on the bars since its search ended, whose PSR says
    whether they confirm its edge. With the owner's incubations of it on the same market.
    """
    found = await use_cases.dossier(
        toolkit,
        store,
        incubations,
        owner=owner.owner_id,
        search_id=search_id,
        definition_hash=definition_hash,
    )
    return await asyncio.to_thread(
        dossier_out, found.search, found.strategy, found.dossier, found.incubations
    )


@router.get(
    "/portfolio",
    summary="Hold saved strategies of several markets together",
    response_model=ChampionPortfolioOut,
    responses=problems(422, 503, 504, s404=NOT_KEPT),
)
async def read_champion_portfolio(
    *,
    owner: OwnerDep,
    store: SearchesDep,
    toolkit: ToolkitDep,
    strategy: Annotated[
        list[Annotated[str, Query(pattern=PICK)]],
        Query(
            max_length=MAX_MEMBERS,
            description="Saved strategies as `search_id:definition_hash`, two to eight; "
            "without any, each market's champion.",
        ),
    ] = [],  # noqa: B006 - FastAPI copies a query list's default
) -> ChampionPortfolioOut:
    """Saved strategies of several markets held together (ADR-0089).

    Each one is measured afresh with its dossier, on its market's costs. Their values are
    compared on the sessions every market shared; the weights (equal and hierarchical risk
    parity) are decided up to the end of the last search, and the portfolio is judged by its
    PSR on the sessions after it, which no search and no weight saw. Without strategies, the
    champions: the best validated strategy of each market's latest search that validated one.
    """
    picks = [(UUID(pick[:36]), pick[37:]) for pick in strategy]
    found = await use_cases.champion_portfolio(
        toolkit, store, owner=owner.owner_id, picks=picks, limit=MAX_MEMBERS
    )
    return await asyncio.to_thread(
        champion_portfolio_out, found.strategies, found.portfolio, champions=found.champions
    )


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
