"""The prediction record: each live call of the direction model and what they are worth.

A direction job on the latest finished bar keeps its call here, and the worker resolves it
when the bar it is about has closed (ADR-0070, ADR-0071). Nothing here writes: a call and
its outcome are written once and never changed.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from investinglab_api import use_cases
from investinglab_api.dependencies import OwnerDep, PredictionsDep
from investinglab_api.mappers import prediction_record_out
from investinglab_api.routers import problems
from investinglab_api.schemas.predictions import PredictionRecordOut

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/predictions", tags=["predictions"])

NO_DATABASE = "The API runs without a database, or the database is not answering."


@router.get(
    "",
    summary="Read the prediction record",
    response_model=PredictionRecordOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def prediction_record(
    owner: OwnerDep,
    store: PredictionsDep,
    symbol: Annotated[
        str | None, Query(min_length=1, description="Only the calls on this symbol.")
    ] = None,
) -> PredictionRecordOut:
    """The owner's calls, in the order they were made, with their outcomes and track record.

    The track record measures the resolved calls whose spans do not overlap: their hits
    against what each promised, the coverage of their conformal sets and whether they drift.
    """
    found = await use_cases.prediction_history(store, owner.owner_id, symbol=symbol)
    return prediction_record_out(found)
