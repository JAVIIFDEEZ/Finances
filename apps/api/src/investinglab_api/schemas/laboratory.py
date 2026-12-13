"""The Laboratory over HTTP: a search for strategies and what passed its gate (ADR-0060).

Thousands of backtests: it is always a background job (``POST /api/v1/jobs/laboratory``). The
answer is what the search tried (its *N*), how each generation went, every candidate the gate
tested with its verdict and how it did on the holdout, and the best strategies the search
found, as hypotheses: none of them is a recommendation.

Every search is recorded, and the next search of the same market is deflated by its trials
too (ADR-0076): ``GET /api/v1/laboratory/searches`` lists them. A market can also be watched:
it is then searched every night with a new seed (ADR-0077), ``/api/v1/laboratory/watches``.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Final, Literal
from uuid import UUID

from pydantic import Field

from investinglab.domain.time import Frequency
from investinglab_api.schemas.backtest import StrategyIn
from investinglab_api.schemas.common import ApiModel, DateRange, FiniteFloat, RequestModel
from investinglab_api.schemas.robustness import VerdictOut

__all__ = [
    "GatedOut",
    "GenerationOut",
    "HoldoutOut",
    "LaboratoryIn",
    "LaboratoryOut",
    "LaboratoryPreset",
    "LaboratorySearchesOut",
    "LaboratoryWatchesOut",
    "ScoredOut",
    "SearchFamilyOut",
    "SearchOut",
    "WatchIn",
    "WatchOut",
]

MAX_SEED: Final = 2**63 - 1
"""The largest seed the registry of searches keeps (a 64-bit integer)."""

type LaboratoryPreset = Literal["fast", "balanced", "thorough"]


class WatchIn(RequestModel):
    """What to search, with the costs of its market and how much to search.

    It is also what a watched market is searched with every night (ADR-0077): each night adds a
    new seed, and searches the whole history.
    """

    symbol: str = Field(min_length=1, description="`SAN.MC`, `BTC/USDT`...")
    frequency: Frequency = Field(default=Frequency.DAY_1, description="Bar frequency.")
    preset: LaboratoryPreset = Field(
        default="fast",
        description="How much to search and test: `fast` (hundreds of backtests), `balanced` "
        "or `thorough` (thousands).",
    )
    direction: Literal["long", "short", "both"] | None = Field(
        default=None, description="The side the search explores; long by default."
    )
    profile: str | None = Field(
        default=None, description="A cost profile (`XMAD`, `binance-usdm`); where it trades."
    )
    taxable: bool | None = Field(
        default=None, description="Whether purchases pay the market's tax, if not presumed."
    )
    commission_bps: FiniteFloat | None = Field(default=None, ge=0, description="Your broker's.")
    minimum_commission: FiniteFloat | None = Field(default=None, ge=0)
    slippage_bps: FiniteFloat | None = Field(default=None, ge=0)
    initial_capital: FiniteFloat = Field(default=10_000.0, gt=0)


class LaboratoryIn(DateRange, WatchIn):
    """A search: what to search, over which bars and with which seed."""

    seed: int | None = Field(
        default=None, ge=0, le=MAX_SEED, description="The search's seed; the preset's."
    )


class GenerationOut(ApiModel):
    """One generation of the search."""

    round: int = Field(description="The round of the search (each restart has a new seed).")
    index: int = Field(description="The generation within its round, from 0.")
    best: float | None = Field(description="The best fitness so far in the round.")
    mean: float | None = Field(description="The mean fitness of the generation.")
    diversity: int = Field(description="Distinct strategies in the population.")
    evaluations: int = Field(description="Strategies scored so far in the round.")
    hypermutation: bool = Field(description="Whether it mutated harder after stagnating.")


class HoldoutOut(ApiModel):
    """A candidate on the holdout: the last bars, which the search never saw."""

    sharpe: float | None = Field(description="Annualised; `null` if it never traded there.")
    total_return: float
    max_drawdown: float | None
    trades: int
    p_value: float | None = Field(
        default=None,
        description="The holdout's test (ADR-0061): the share of 199 shuffles of the holdout in "
        "which the best of the robust candidates scored at least as much; validated at 1 % or "
        "less. `null` if the gate did not call it robust or it never traded there.",
    )


class GatedOut(ApiModel):
    """A candidate the gate tested: its search score, its verdict and the holdout."""

    strategy: StrategyIn
    definition_hash: str
    fitness: float | None = Field(description="Its score in the search; `null` if none.")
    standing: Literal["validated", "candidate", "rejected"] = Field(
        description="Validated: robust, and the holdout's test confirms it (p ≤ 1 %); "
        "candidate: robust, not confirmed by the holdout; rejected: not robust."
    )
    verdict: VerdictOut
    holdout: HoldoutOut


class ScoredOut(ApiModel):
    """A strategy the search scored."""

    strategy: StrategyIn
    definition_hash: str
    fitness: float


class LaboratoryOut(ApiModel):
    """What the Laboratory searched, how much it tried and what passed its gate."""

    symbol: str
    name: str
    currency: str
    frequency: str
    start: date | datetime = Field(description="First bar searched.")
    end: date | datetime = Field(description="Last bar of the holdout.")
    holdout_start: date | datetime = Field(description="First bar of the holdout.")
    preset: LaboratoryPreset
    direction: Literal["long", "short", "both"]
    seed: int
    tried: int = Field(description="Strategies this search backtested.")
    prior_tried: int = Field(
        description="Strategies the earlier searches of this market had tried (same owner, "
        "symbol and frequency); 0 without a database."
    )
    deflated_by: int = Field(
        description="The N of the deflated Sharpe ratio: this search's trials and the earlier ones."
    )
    refused: int = Field(description="Strategies the backtest refused (not trials).")
    sampled: int = Field(description="Trials in the sample the PBO and the deflated Sharpe read.")
    generations: list[GenerationOut]
    gated: list[GatedOut] = Field(description="Every candidate the gate tested, in order.")
    hall_of_fame: list[ScoredOut] = Field(description="The best strategies found, best first.")


class SearchOut(ApiModel):
    """A Laboratory search as the registry keeps it."""

    id: UUID
    recorded_at: datetime = Field(description="When it was recorded, once it had ended.")
    symbol: str = Field(description="The market, trimmed and in capitals: its family.")
    frequency: str
    start: date | datetime = Field(description="First bar searched.")
    end: date | datetime = Field(description="Last bar of the holdout.")
    holdout_start: date | datetime = Field(description="First bar of the holdout.")
    preset: str
    seed: int
    direction: Literal["long", "short", "both", "auto"]
    tried: int = Field(description="Strategies it backtested.")
    prior_tried: int = Field(description="Strategies of its market tried before it.")
    refused: int = Field(description="Strategies the backtest refused (not trials).")
    gated: int = Field(description="Candidates its gate tested.")
    finalists: list[str] = Field(
        description="Definition hashes of the strategies that passed the gate, best first."
    )


class SearchFamilyOut(ApiModel):
    """The searches of one market: what its next search is deflated by."""

    symbol: str
    frequency: str
    searches: int = Field(description="How many searches it has.")
    tried: int = Field(description="Strategies they backtested between them.")
    last: datetime = Field(description="When the most recent one was recorded.")


class LaboratorySearchesOut(ApiModel):
    """The markets searched and the most recent searches, newest first."""

    families: list[SearchFamilyOut]
    searches: list[SearchOut]


class WatchOut(ApiModel):
    """A market the Laboratory searches every night, with what it is searched with."""

    id: UUID
    symbol: str = Field(description="The market, trimmed and in capitals: its family.")
    frequency: Frequency
    preset: LaboratoryPreset
    direction: Literal["long", "short", "both"] | None = Field(
        description="The side it explores; long when `null`."
    )
    profile: str | None = Field(description="Its cost profile; where it trades when `null`.")
    taxable: bool | None
    commission_bps: float | None
    minimum_commission: float | None
    slippage_bps: float | None
    initial_capital: float
    created_at: datetime = Field(description="When it was first watched.")
    updated_at: datetime = Field(description="When what it is searched with last changed.")
    next_night: datetime = Field(description="When its next search is queued for.")
    last_night: datetime | None = Field(description="When its last search was queued.")
    last_job: UUID | None = Field(description="That search's job, in `/api/v1/jobs`.")
    nights: int = Field(description="Searches it has queued.")
    skipped: int = Field(
        description="Nights it skipped because the search before had not finished."
    )


class LaboratoryWatchesOut(ApiModel):
    """The markets watched, the first watched first."""

    nightly_at: time = Field(description="When they are searched every night, in UTC.")
    watches: list[WatchOut]
