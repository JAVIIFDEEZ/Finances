"""Portfolio incubation: strategies fixed together now, judged forward together (ADR-0090).

Fixing a portfolio keeps its members, their markets, costs and weights, stamped with the
moment the API received them; nothing here changes or removes one, and fixing the same
members and weights again returns the first, with its first moment. Its verdict is a
background job (``POST /api/v1/jobs/portfolio-incubation``).
"""

from __future__ import annotations

from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Request, Response

from investinglab_api import use_cases
from investinglab_api.dependencies import OwnerDep, PortfolioIncubationsDep, ToolkitDep
from investinglab_api.mappers import portfolio_incubation_list_out, portfolio_incubation_out
from investinglab_api.routers import problems
from investinglab_api.schemas.portfolio_incubation import (
    PortfolioIncubationIn,
    PortfolioIncubationListOut,
    PortfolioIncubationOut,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/portfolio-incubations", tags=["portfolio-incubations"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
NO_DATABASE_OR_BARS: Final = f"{NO_DATABASE[:-1]}; or no source could deliver its bars."
NO_BARS: Final = "No source has bars of that symbol."
NOT_FOUND: Final = "The owner has no such portfolio incubation."
ALREADY_FIXED: Final[dict[int | str, dict[str, Any]]] = {
    200: {
        "model": PortfolioIncubationOut,
        "description": "The same members and weights were already fixed: the first portfolio.",
    }
}


@router.post(
    "",
    summary="Fix a portfolio of strategies to incubate",
    status_code=201,
    response_model=PortfolioIncubationOut,
    responses={**ALREADY_FIXED, **problems(422, 504, s404=NO_BARS, s503=NO_DATABASE_OR_BARS)},
)
async def fix_portfolio_incubation(  # noqa: PLR0917 - a request, its owner, its store and the core
    body: PortfolioIncubationIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    store: PortfolioIncubationsDep,
    toolkit: ToolkitDep,
) -> PortfolioIncubationOut:
    """Start a portfolio's forward record now: only the bars that open from now count.

    Two to eight strategies, each on its market with its costs and a share of the capital;
    the shares add up to one. `fixed_at` is the moment the API received it, and the policy
    can only ask more than CryptoWorld's gate. The same members and weights again, in any
    order and with any costs or capital, answer `200` with the first portfolio, untouched:
    its clock does not restart. Nothing is fixed that could never be judged: each member's
    bars must answer and its market's costs resolve.
    """
    plan = body.to_plan()  # the core's rules fail now
    stored, created = await use_cases.fix_portfolio_incubation(toolkit, store, owner.owner_id, plan)
    location = request.url_for("read_portfolio_incubation", portfolio_id=stored.id)
    response.headers["Location"] = str(location)
    if not created:
        response.status_code = 200
    return portfolio_incubation_out(stored)


@router.get(
    "",
    summary="List the portfolios that incubate",
    response_model=PortfolioIncubationListOut,
    responses=problems(s503=NO_DATABASE),
)
async def list_portfolio_incubations(
    owner: OwnerDep, store: PortfolioIncubationsDep
) -> PortfolioIncubationListOut:
    """Every portfolio the owner has fixed, from the most recently fixed."""
    found = await use_cases.portfolio_incubations(store, owner.owner_id)
    return portfolio_incubation_list_out(found)


@router.get(
    "/{portfolio_id}",
    name="read_portfolio_incubation",
    summary="Read a portfolio incubation",
    response_model=PortfolioIncubationOut,
    responses=problems(422, s404=NOT_FOUND, s503=NO_DATABASE),
)
async def read_portfolio_incubation(
    portfolio_id: UUID, owner: OwnerDep, store: PortfolioIncubationsDep
) -> PortfolioIncubationOut:
    """A portfolio as it was fixed, with the moment it was fixed."""
    found = await use_cases.portfolio_incubation(store, owner.owner_id, portfolio_id)
    return portfolio_incubation_out(found)
