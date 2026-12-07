"""Health checks, providers and the modules of the master."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request

from investinglab.config import get_logger
from investinglab.modules import REGISTRY
from investinglab.reporting.methodology import METHODOLOGY
from investinglab_api.dependencies import HeartbeatsDep, ToolkitDep
from investinglab_api.mappers import (
    calibration_out,
    health_out,
    method_note_out,
    module_out,
    provider_out,
    source_status_out,
)
from investinglab_api.routers import problems
from investinglab_api.schemas.meta import HealthOut, ModuleOut, ProviderOut, SourceStatusOut
from investinglab_api.schemas.methodology import MethodNoteOut, VerdictCalibrationOut

__all__ = ["router"]

router = APIRouter()
log = get_logger(__name__)

Language = Annotated[Literal["es", "en"], Query(description="Language of the texts.")]


def _offline(request: Request) -> bool:
    return bool(request.app.state.core_settings.offline)


@router.get("/health/live", tags=["health"], summary="Liveness", response_model=HealthOut)
async def live(request: Request, toolkit: ToolkitDep) -> HealthOut:
    """The process is up."""
    return health_out(toolkit.providers, offline=_offline(request))


@router.get("/health/ready", tags=["health"], summary="Readiness", response_model=HealthOut)
async def ready(request: Request, toolkit: ToolkitDep) -> HealthOut:
    """The service can answer: the toolkit is wired; the database and its workers are reported.

    The endpoints that need no stored state keep working without a database, so its state is
    information here, not a failure; so is a missing worker (the jobs wait in the queue).
    """
    database = getattr(request.app.state, "database", None)
    state = "not_configured" if database is None else str(await database.status())
    if state not in {"not_configured", "ok"}:
        log.warning("database_not_ready", state=state)
    workers = await database.live_workers() if database is not None and state == "ok" else None
    return health_out(toolkit.providers, offline=_offline(request), database=state, workers=workers)


@router.get(
    "/api/v1/sources",
    tags=["system"],
    summary="Status of the data sources",
    response_model=list[SourceStatusOut],
    responses=problems(s503="The API runs without a database, or the database is not answering."),
)
async def sources(heartbeats: HeartbeatsDep) -> list[SourceStatusOut]:
    """Whether each source answered its last check, and how fresh its data was (ADR-0047).

    The worker checks every source each quarter of an hour; a source never checked yet is
    not listed.
    """
    return [source_status_out(status) for status in await heartbeats.statuses()]


@router.get(
    "/api/v1/providers",
    tags=["system"],
    summary="Data providers",
    response_model=list[ProviderOut],
)
async def providers(toolkit: ToolkitDep) -> list[ProviderOut]:
    """Registered providers, in order of preference, and what each can serve."""
    return [
        provider_out(name, capabilities)
        for name, capabilities in toolkit.provider_capabilities().items()
    ]


@router.get(
    "/api/v1/modules",
    tags=["system"],
    summary="Modules of the master",
    response_model=list[ModuleOut],
)
async def modules(language: Language = "es") -> list[ModuleOut]:
    """Every registered module with its requirement → code → test traceability."""
    return [module_out(module, language) for module in REGISTRY]


@router.get(
    "/api/v1/modules/{slug}",
    tags=["system"],
    summary="One module of the master",
    response_model=ModuleOut,
    responses={404: {"description": "No module has that slug."}},
)
async def module(slug: str, language: Language = "es") -> ModuleOut:
    """A module and its traceability."""
    try:
        found = REGISTRY.get(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No module {slug!r}") from None
    return module_out(found, language)


@router.get(
    "/api/v1/methodology",
    tags=["system"],
    summary="How each figure is computed",
    response_model=list[MethodNoteOut],
)
async def methodology(language: Language = "es") -> list[MethodNoteOut]:
    """Every note of the methodology, area by area, with the response fields it explains.

    What each figure is, how it is computed and what it does not say (ADR-0057).
    """
    return [method_note_out(note, language) for note in METHODOLOGY.values()]


@router.get(
    "/api/v1/methodology/calibration",
    tags=["system"],
    summary="How the robustness verdict was calibrated",
    response_model=VerdictCalibrationOut,
)
async def calibration() -> VerdictCalibrationOut:
    """The verdict's weights and thresholds, and how often they approve (ADR-0058).

    The calibrated policy and CryptoWorld's, with what each calls robust on SYNTHETIC worlds
    whose truth is known: null worlds, where every robust is a false positive, and worlds
    with memory, by the true Sharpe ratio of the strategy tested. Measured on the half of
    the worlds the policy was not chosen on.
    """
    return calibration_out()
