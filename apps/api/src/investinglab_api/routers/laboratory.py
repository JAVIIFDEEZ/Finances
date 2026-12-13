"""The Laboratory's searches: each one counts for the next search of its market (ADR-0076).

A search is a background job (``POST /api/v1/jobs/laboratory``). Once it ends, the worker
records it, and the next search of the same symbol and frequency is deflated by its trials
too. Nothing here changes or removes a search: forgetting one would hide its trials.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Query

from investinglab.domain.time import Frequency
from investinglab.ports import SEARCHES_LISTED
from investinglab_api import use_cases
from investinglab_api.dependencies import OwnerDep, SearchesDep
from investinglab_api.mappers import laboratory_searches_out
from investinglab_api.routers import problems
from investinglab_api.schemas.laboratory import LaboratorySearchesOut

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/laboratory", tags=["laboratory"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
MAX_LISTED: Final = 500
"""The most searches one listing returns."""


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
