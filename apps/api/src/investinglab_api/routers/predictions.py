"""The record of predictions: the direction model's live calls and what they are worth.

A direction job keeps its call on the latest bar, and the worker resolves it on the bar
``horizon`` bars later (ADR-0070, ADR-0071). These endpoints only read: no call is made,
changed or resolved here.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from investinglab_api import use_cases
from investinglab_api.dependencies import OwnerDep, PredictionsDep
from investinglab_api.mappers import prediction_history_out, track_record_out
from investinglab_api.routers import problems
from investinglab_api.schemas.predictions import (
    MAX_HISTORY,
    PredictionHistoryOut,
    TrackRecordOut,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/predictions", tags=["predictions"])

NO_DATABASE = "The API runs without a database, or the database is not answering."

Symbol = Annotated[
    str | None, Query(min_length=1, description="Only this symbol's calls (`BTC/USDT`...).")
]


@router.get(
    "",
    summary="The direction model's calls and their outcomes",
    response_model=PredictionHistoryOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def history(
    owner: OwnerDep,
    store: PredictionsDep,
    symbol: Symbol = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_HISTORY, description="Most calls listed, newest first.")
    ] = 100,
) -> PredictionHistoryOut:
    """Each call on the latest bar as it was made, with its outcome once its bar closed.

    A call stays `pending` until the worker sees the bar it is about; one whose bar is missing
    is a `gap`, never resolved on a later bar.
    """
    entries = await use_cases.prediction_history(store, owner.owner_id, symbol)
    return prediction_history_out(entries, limit)


@router.get(
    "/track-record",
    summary="What the live calls are worth",
    response_model=TrackRecordOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def track_record(
    owner: OwnerDep, store: PredictionsDep, symbol: Symbol = None
) -> TrackRecordOut:
    """The hits of the calls whose spans do not overlap against what each promised.

    With the coverage of their conformal sets and whether the model drifted: `watch` or
    `drift` when it hits less than it promised beyond chance.
    """
    found = await use_cases.prediction_track_record(store, owner.owner_id, symbol)
    return track_record_out(found, symbol)
