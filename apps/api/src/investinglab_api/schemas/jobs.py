"""Background jobs over HTTP: submitted with ``202 Accepted``, then read until they finish."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from investinglab.ports import JobStatus
from investinglab_api.schemas.analysis import SimulationIn, SimulationOut
from investinglab_api.schemas.backtest import BacktestIn, BacktestOut
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.conviction import ConvictionIn, ConvictionOut
from investinglab_api.schemas.direction import DirectionIn, DirectionOut
from investinglab_api.schemas.incubation import IncubationJobParameters, IncubationVerdictOut
from investinglab_api.schemas.laboratory import LaboratoryIn, LaboratoryOut
from investinglab_api.schemas.parameter_space import ParameterSpaceIn, ParameterSpaceOut
from investinglab_api.schemas.portfolio_incubation import (
    PortfolioIncubationJobParameters,
    PortfolioIncubationVerdictOut,
)
from investinglab_api.schemas.retests import RetestsIn, RetestsOut
from investinglab_api.schemas.robustness import RobustnessIn, RobustnessOut

__all__ = [
    "BacktestJobOut",
    "ConvictionJobOut",
    "DirectionJobOut",
    "IncubationJobOut",
    "JobDetailOut",
    "JobErrorOut",
    "JobOut",
    "JobPage",
    "LaboratoryJobOut",
    "ParameterSpaceJobOut",
    "PortfolioIncubationJobOut",
    "RetestsJobOut",
    "RobustnessJobOut",
    "SimulationJobOut",
]


class JobErrorOut(ApiModel):
    """Why a job failed, shaped like the API's Problem Details."""

    type: str = Field(description="URI of the kind of problem, documented in the API guide.")
    title: str
    detail: str


class JobOut(ApiModel):
    """A background job: where it is and, once finished, how it ended."""

    id: UUID
    kind: str = Field(
        description=(
            "What it runs (`simulation`, `backtest`, `robustness`, `retests`, "
            "`parameter_space`, `conviction`, `laboratory`, `direction`, `incubation`, "
            "`portfolio_incubation`); says what its result is."
        )
    )
    status: JobStatus
    progress: float | None = Field(description="Fraction done, from 0 to 1, when known.")
    stage: str | None = Field(
        description=(
            "What it is doing now (`loading`, `simulating`, `backtesting`, `searching`, "
            "`testing`, `modelling`, `summarising`)."
        )
    )
    cancel_requested: bool = Field(description="Its owner asked to stop it while it ran.")
    attempts: int = Field(description="Times a worker started it (more after a lost worker).")
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: JobErrorOut | None = Field(description="Why it failed, once failed.")


class SimulationJobOut(JobOut):
    """A Monte Carlo simulation run in the background."""

    kind: Literal["simulation"]
    parameters: SimulationIn = Field(description="The simulation as it was submitted.")
    result: SimulationOut | None = Field(
        description="What `POST /api/v1/simulations` would answer, once succeeded."
    )


class BacktestJobOut(JobOut):
    """A backtest run in the background."""

    kind: Literal["backtest"]
    parameters: BacktestIn = Field(description="The backtest as it was submitted.")
    result: BacktestOut | None = Field(description="What trading the strategy did, once succeeded.")


class RobustnessJobOut(JobOut):
    """Every robustness control of a strategy, run in the background (ADR-0055)."""

    kind: Literal["robustness"]
    parameters: RobustnessIn = Field(description="The request as it was submitted.")
    result: RobustnessOut | None = Field(
        description="The controls and the verdict, once succeeded."
    )


class RetestsJobOut(JobOut):
    """A strategy's retest cascade, run in the background (ADR-0063)."""

    kind: Literal["retests"]
    parameters: RetestsIn = Field(description="The request as it was submitted.")
    result: RetestsOut | None = Field(
        description="Each retest, its figures and whether it survives, once succeeded."
    )


class ParameterSpaceJobOut(JobOut):
    """A strategy's whole parameter space, backtested in the background (ADR-0064)."""

    kind: Literal["parameter_space"]
    parameters: ParameterSpaceIn = Field(description="The request as it was submitted.")
    result: ParameterSpaceOut | None = Field(
        description="Each combination's Sharpe ratio and what they say, once succeeded."
    )


class ConvictionJobOut(JobOut):
    """A strategy sized by its meta-model's conviction, in the background (ADR-0066)."""

    kind: Literal["conviction"]
    parameters: ConvictionIn = Field(description="The request as it was submitted.")
    result: ConvictionOut | None = Field(
        description="The labels, the meta-model and the sized strategy, once succeeded."
    )


class LaboratoryJobOut(JobOut):
    """A search for strategies and its gate, run in the background (ADR-0060)."""

    kind: Literal["laboratory"]
    parameters: LaboratoryIn = Field(description="The request as it was submitted.")
    result: LaboratoryOut | None = Field(
        description="What it tried and what passed its gate, once succeeded."
    )


class DirectionJobOut(JobOut):
    """The direction model, trained and judged in the background (ADR-0069)."""

    kind: Literal["direction"]
    parameters: DirectionIn = Field(description="The request as it was submitted.")
    result: DirectionOut | None = Field(
        description="Its call on the last bar and what it is worth, once succeeded."
    )


class IncubationJobOut(JobOut):
    """The verdict of a strategy that incubates, judged in the background (ADR-0075)."""

    kind: Literal["incubation"]
    parameters: IncubationJobParameters = Field(
        description="The incubation as it was fixed, read when the job was submitted."
    )
    result: IncubationVerdictOut | None = Field(
        description="Each requirement and what is missing for it, once succeeded."
    )


class PortfolioIncubationJobOut(JobOut):
    """The verdict of a portfolio that incubates, judged in the background (ADR-0090)."""

    kind: Literal["portfolio_incubation"]
    parameters: PortfolioIncubationJobParameters = Field(
        description="The portfolio as it was fixed, read when the job was submitted."
    )
    result: PortfolioIncubationVerdictOut | None = Field(
        description="Each requirement and what is missing for it, once succeeded."
    )


JobDetailOut = Annotated[
    SimulationJobOut
    | BacktestJobOut
    | RobustnessJobOut
    | RetestsJobOut
    | ParameterSpaceJobOut
    | ConvictionJobOut
    | LaboratoryJobOut
    | DirectionJobOut
    | IncubationJobOut
    | PortfolioIncubationJobOut,
    Field(discriminator="kind"),
]
"""A job with its parameters and result: their shape follows its kind."""


class JobPage(ApiModel):
    """A page of jobs, most recently submitted first (without their parameters or results)."""

    items: list[JobOut]
    next_cursor: str | None = Field(
        description="Send it as `cursor` to get the next page; null on the last one."
    )
