"""Incubation: strategies fixed now to run forward before real money (ADR-0074, ADR-0075).

Fixing a strategy keeps it as it is, stamped with the moment the API received it; nothing
here changes or removes one, and fixing the same strategy again on the same market returns
the first, with its first moment. Its verdict is a background job
(``POST /api/v1/jobs/incubation``).
"""

from __future__ import annotations

from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Request, Response

from investinglab_api import use_cases
from investinglab_api.dependencies import IncubationsDep, OwnerDep, ToolkitDep
from investinglab_api.mappers import incubation_list_out, incubation_out
from investinglab_api.routers import problems
from investinglab_api.schemas.incubation import IncubationIn, IncubationListOut, IncubationOut

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/incubations", tags=["incubations"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
NO_DATABASE_OR_BARS: Final = f"{NO_DATABASE[:-1]}; or no source could deliver its bars."
NO_BARS: Final = "No source has bars of that symbol."
NOT_FOUND: Final = "The owner has no such incubation."
ALREADY_FIXED: Final[dict[int | str, dict[str, Any]]] = {
    200: {
        "model": IncubationOut,
        "description": "The strategy was already fixed on that market: the first incubation.",
    }
}


@router.post(
    "",
    summary="Fix a strategy to incubate",
    status_code=201,
    response_model=IncubationOut,
    responses={**ALREADY_FIXED, **problems(422, 504, s404=NO_BARS, s503=NO_DATABASE_OR_BARS)},
)
async def fix_incubation(  # noqa: PLR0917 - a request, its owner, its store and the core
    body: IncubationIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    store: IncubationsDep,
    toolkit: ToolkitDep,
) -> IncubationOut:
    """Start a strategy's forward record now: only the bars that open from now count.

    The strategy is kept as its definition, with its market, its costs and its policy, and
    `fixed_at` is the moment the API received it. The policy can only ask more than
    CryptoWorld's gate. The same strategy on the same symbol and frequency again answers
    `200` with the first incubation, untouched: its clock does not restart. Nothing is
    fixed that could never be judged: its bars must answer and its market's costs resolve.
    """
    plan = body.to_plan()  # the core's rules fail now
    stored, created = await use_cases.fix_incubation(toolkit, store, owner.owner_id, plan)
    response.headers["Location"] = str(request.url_for("read_incubation", incubation_id=stored.id))
    if not created:
        response.status_code = 200
    return incubation_out(stored)


@router.get(
    "",
    summary="List the strategies that incubate",
    response_model=IncubationListOut,
    responses=problems(s503=NO_DATABASE),
)
async def list_incubations(owner: OwnerDep, store: IncubationsDep) -> IncubationListOut:
    """Every strategy the owner has fixed, from the most recently fixed."""
    return incubation_list_out(await use_cases.incubations(store, owner.owner_id))


@router.get(
    "/{incubation_id}",
    name="read_incubation",
    summary="Read an incubation",
    response_model=IncubationOut,
    responses=problems(422, s404=NOT_FOUND, s503=NO_DATABASE),
)
async def read_incubation(
    incubation_id: UUID, owner: OwnerDep, store: IncubationsDep
) -> IncubationOut:
    """A strategy as it was fixed, with the moment it was fixed."""
    return incubation_out(await use_cases.incubation(store, owner.owner_id, incubation_id))
