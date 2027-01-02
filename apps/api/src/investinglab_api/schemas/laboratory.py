"""The Laboratory over HTTP: a search for strategies and what passed its gate (ADR-0060).

Thousands of backtests: it is always a background job (``POST /api/v1/jobs/laboratory``). The
answer is what the search tried (its *N*), how each generation went, every candidate the gate
tested with its verdict and how it did on the holdout, and the best strategies the search
found, as hypotheses: none of them is a recommendation.

Every search is recorded, and the next search of the same market is deflated by its trials
too (ADR-0076): ``GET /api/v1/laboratory/searches`` lists them, and the strategies they kept,
as they were judged, are ``GET /api/v1/laboratory/strategies`` (ADR-0087). A market can also
be watched: it is then searched every night with a new seed (ADR-0077),
``/api/v1/laboratory/watches``.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Final, Literal
from uuid import UUID

from pydantic import Field

from investinglab.domain.time import Frequency
from investinglab_api.schemas.backtest import SignificanceOut, StrategyIn
from investinglab_api.schemas.common import (
    ApiModel,
    DateRange,
    FiniteFloat,
    Point,
    RequestModel,
)
from investinglab_api.schemas.incubation import IncubationOut
from investinglab_api.schemas.robustness import DeflatedOut, PermutationOut, VerdictOut

__all__ = [
    "BookMemberOut",
    "BookOut",
    "BookVariantOut",
    "GatedOut",
    "GenerationOut",
    "HeldTogetherOut",
    "HoldoutOut",
    "HoldoutRecordOut",
    "LaboratoryIn",
    "LaboratoryOut",
    "LaboratoryPreset",
    "LaboratorySearchesOut",
    "LaboratoryWatchesOut",
    "SavedStrategiesOut",
    "SavedStrategyOut",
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


class NearMissOut(ApiModel):
    """What alone kept a rejected candidate from *robust*, and by how much (ADR-0078).

    It changes no verdict and no threshold: the margin is reported, nothing moves.
    """

    obstacle: Literal["score", "overfitting", "instability"] = Field(
        description="score: the controls that weigh scored short of `robust_from`; "
        "overfitting: its PBO capped a robust score; instability: its recursive instability "
        "alone took the score below `robust_from`."
    )
    observed: float | None = Field(
        description="What it measured: its score (0-100) or its PBO; `null` for instability."
    )
    required: float | None = Field(
        description="What robust asks: `robust_from`, or the highest PBO that does not cap "
        "the score; `null` for instability."
    )
    gap: float | None = Field(description="How far it fell short, in the obstacle's units.")
    gap_ratio: float | None = Field(
        description="The gap over the threshold, comparable between obstacles; `null` "
        "without a scale."
    )


class GatedOut(ApiModel):
    """A candidate the gate tested: its search score, its verdict and the holdout."""

    strategy: StrategyIn
    definition_hash: str
    fitness: float | None = Field(description="Its score in the search; `null` if none.")
    standing: Literal["validated", "candidate", "rejected"] = Field(
        description="Validated: robust and it earned on the holdout; candidate: robust, not "
        "confirmed by the holdout; rejected: not robust."
    )
    verdict: VerdictOut
    deflated: DeflatedOut | None = Field(
        default=None,
        description="Its deflated Sharpe ratio, against the trials tried when it was gated "
        "(the earlier searches' too); `null` without a Sharpe ratio, or in a result kept "
        "before it was published.",
    )
    near_miss: NearMissOut | None = Field(
        default=None,
        description="What alone kept it from robust, if one thing did: `null` if it is "
        "robust, read the future, was kept out by more than one obstacle, or in a result "
        "kept before it was published.",
    )
    permutation: PermutationOut | None = Field(
        default=None,
        description="Its permutation test, every strategy the gate sampled scored on each "
        "shuffle too: its null and where it stands in it; `null` in a result kept before it "
        "was published.",
    )
    holdout: HoldoutOut


class LuckPointOut(ApiModel):
    """A point of the luck curve: the best Sharpe ratio expected of so many trials without edge."""

    trials: int
    expected: float = Field(description="Expected best per-period Sharpe ratio of `trials`.")


class LuckOut(ApiModel):
    """What a search as wide as this one, without edge, would be expected to find (ADR-0053)."""

    variance: float = Field(description="Variance of the sampled trials' per-period Sharpe ratios.")
    sampled: int = Field(description="Sampled trials with a Sharpe ratio, which gave the variance.")
    expected: float = Field(
        description="Expected best per-period Sharpe ratio of every trial (`deflated_by`)."
    )
    alone: float = Field(
        description="Expected best per-period Sharpe ratio of this search's trials alone (`tried`)."
    )
    curve: list[LuckPointOut] = Field(
        description="The expected best against the number of trials, up to `deflated_by`."
    )


class ScoredOut(ApiModel):
    """A strategy the search scored."""

    strategy: StrategyIn
    definition_hash: str
    fitness: float


class ParetoPointOut(ApiModel):
    """A strategy the search scored that no other beats on all three objectives at once."""

    strategy: StrategyIn
    definition_hash: str
    fitness: float = Field(description="Its score in the search.")
    out_of_sample: float = Field(
        description="Mean annualised Sharpe ratio of its walk-forward's tests (higher better)."
    )
    max_drawdown: float = Field(
        description="Worst drawdown on the history searched, a non-positive fraction "
        "(closer to zero better)."
    )
    overfit_gap: float = Field(
        description="What its Sharpe ratio lost out of sample (lower better)."
    )
    gated: bool = Field(description="Whether the gate tested it.")


class HoldoutRecordOut(ApiModel):
    """What a strategy, or several held together, did on the holdout."""

    total_return: float = Field(
        description="Final value over the capital it started with, less one."
    )
    max_drawdown: float = Field(
        description="Worst fall from a running peak, counting the initial capital (non-positive)."
    )
    significance: SignificanceOut = Field(
        description="Its Sharpe ratio on the holdout with its 95 % interval, PSR and minimum "
        "track record, as a backtest's (ADR-0052); `bars` are the holdout's."
    )


class BookMemberOut(ApiModel):
    """A strategy of the book: robust, and a source of return of its own."""

    definition_hash: str = Field(description="Its `definition_hash` among `gated`.")
    fitness: float | None = Field(description="Its score in the search.")
    holdout: HoldoutRecordOut = Field(description="What it did alone on the holdout.")


class BookVariantOut(ApiModel):
    """A robust strategy set aside because it duplicates a member of the book."""

    definition_hash: str = Field(description="Its `definition_hash` among `gated`.")
    of: str = Field(description="The `definition_hash` of the member it duplicates.")
    correlation: float = Field(
        description="Correlation of their returns bar by bar in the search (either sign is the "
        "same source)."
    )


class HeldTogetherOut(ApiModel):
    """The book's members with the capital split once between them, each trading its share."""

    weights: list[float] = Field(
        description="Each member's share of the capital, in the order of `members`; they add "
        "up to one. Decided on the history searched."
    )
    holdout: HoldoutRecordOut = Field(description="What the members so held did on the holdout.")
    effective_bets: float = Field(
        description="`1 / sum(w^2)`: as many as members at equal weight, one when one member "
        "takes everything."
    )
    diversification: float | None = Field(
        description="Weighted volatility of the members over the volatility of the whole, on "
        "the history searched: one when they move as one, higher the more they offset; `null` "
        "without volatility."
    )


class BookOut(ApiModel):
    """The robust strategies of a search with different sources of return (ADR-0079)."""

    members: list[BookMemberOut] = Field(description="The strategies kept, best fitness first.")
    variants: list[BookVariantOut] = Field(
        description="The robust strategies set aside, each with the member it duplicates."
    )
    threshold: float = Field(
        description="The absolute correlation from which two strategies are the same source."
    )
    unmeasured: int = Field(description="Pairs compared whose correlation could not be measured.")
    correlation: list[list[float | None]] = Field(
        description="The correlation of the members' returns in the search, in their order; "
        "`null` where a pair cannot be measured."
    )
    equal: HeldTogetherOut | None = Field(
        description="The members at equal weight; `null` with fewer than two."
    )
    hrp: HeldTogetherOut | None = Field(
        description="The members by hierarchical risk parity; `null` with fewer than two, or "
        "when one never moved in the search."
    )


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
    luck: LuckOut | None = Field(
        default=None,
        description="The bar a search this wide sets without edge; `null` in a result kept "
        "before it was published.",
    )
    generations: list[GenerationOut]
    gated: list[GatedOut] = Field(description="Every candidate the gate tested, in order.")
    hall_of_fame: list[ScoredOut] = Field(description="The best strategies found, best first.")
    frontier: list[ParetoPointOut] = Field(
        default_factory=list,
        description="The strategies it scored that no other beats on out-of-sample Sharpe, "
        "drawdown and overfitting at once, best out-of-sample Sharpe first (ADR-0059); empty "
        "in a result kept before it was published.",
    )
    book: BookOut | None = Field(
        default=None,
        description="Its robust strategies with different sources of return, and how they did "
        "held together on the holdout (ADR-0079); `null` in a result kept before it was "
        "published.",
    )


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


class SavedStrategyOut(ApiModel):
    """A strategy a search kept, with what it was judged on (ADR-0087).

    The figures are those of the day it was found: trying it again gives new ones, which do
    not replace these.
    """

    search_id: UUID = Field(description="The search that found it.")
    recorded_at: datetime = Field(description="When its search was recorded.")
    symbol: str = Field(description="The market it was found on: its search's family.")
    frequency: str
    holdout_start: date | datetime = Field(description="First bar of its holdout.")
    end: date | datetime = Field(description="Last bar of its holdout.")
    rank: int = Field(description="Its place among its search's finalists, from 0 (the best).")
    strategy: StrategyIn
    definition_hash: str
    standing: Literal["validated", "candidate"] = Field(
        description="Validated: robust and it earned on the holdout; candidate: robust, not "
        "confirmed by the holdout. A rejected strategy is never kept."
    )
    fitness: float = Field(description="Its score in the search.")
    score: int = Field(description="Its robustness verdict's score, 0-100.")
    holdout_sharpe: float | None = Field(
        description="Annualised, on the holdout; `null` if it never traded there."
    )
    holdout_return: float = Field(description="Total return on the holdout, net of costs.")
    holdout_trades: int = Field(description="Trades it closed on the holdout.")


class SavedStrategiesOut(ApiModel):
    """The strategies the searches kept: newest search first, each from its best."""

    strategies: list[SavedStrategyOut]


class DossierPeriodOut(ApiModel):
    """One stretch of a dossier: a backtest that starts flat on its first bar (ADR-0088)."""

    stretch: Literal["search", "holdout", "since"] = Field(
        description="The search's bars, which chose it; its holdout, which it did not see "
        "while choosing; or the bars since the search ended."
    )
    start: date | datetime = Field(description="Its first bar.")
    end: date | datetime = Field(description="Its last bar.")
    bars: int
    trades: int = Field(description="Positions it opened in the stretch.")
    total_return: float = Field(description="Net of costs.")
    buy_and_hold: float = Field(description="Holding the instrument over the same bars.")
    sharpe: float | None = Field(description="Annualised; `null` if it never traded.")
    max_drawdown: float | None = Field(description="Worst fall from a peak (non-positive).")
    psr: float | None = Field(
        description="Probability that its true Sharpe ratio is above zero; `null` without "
        "trades or where it cannot be estimated."
    )
    bars_needed: int | None = Field(
        description="Bars it would take to claim its edge at `confidence`; `null` if no "
        "history would, or it cannot be estimated."
    )


class DossierOut(ApiModel):
    """A saved strategy's dossier: what it was judged on and what came after (ADR-0088).

    Measured when asked, on bars downloaded afresh; what the registry kept does not change.
    """

    strategy: SavedStrategyOut = Field(description="What the registry kept.")
    search: SearchOut = Field(description="The search that found it.")
    currency: str
    profile: str | None = Field(description="The market's cost profile it was traded with.")
    initial_capital: float
    reproduced: bool = Field(
        description="Its holdout, measured again, gives the trades, Sharpe ratio and return "
        "the registry kept: the same data and costs."
    )
    evidence: Literal["confirmed", "undecided", "contradicted", "unmeasured"] = Field(
        description="What the bars since the search say of its edge, by their PSR."
    )
    confidence: float = Field(description="The PSR that confirms an edge (one minus it refutes).")
    periods: list[DossierPeriodOut] = Field(
        description="The search's bars, its holdout and, if there are any, the bars since."
    )
    equity: list[Point] = Field(
        description="One backtest over every bar, only to draw: each stretch has its figures."
    )
    incubations: list[IncubationOut] = Field(
        description="The owner's incubations of it on the same market and bars, newest first."
    )


class PortfolioRecordOut(ApiModel):
    """What a strategy, or several held together, did over a window of shared sessions."""

    total_return: float = Field(
        description="Final value over the value it started the window with, less one."
    )
    max_drawdown: float = Field(
        description="Worst fall from a running peak, counting the value it started with "
        "(non-positive)."
    )
    significance: SignificanceOut = Field(
        description="Its Sharpe ratio from session to session with its 95 % interval, PSR and "
        "minimum track record (ADR-0052); `bars` are the returns, one per shared session "
        "after the first, and `min_track_record` counts sessions."
    )


class PortfolioMemberOut(ApiModel):
    """One strategy of the champion portfolio, with what it did on its own (ADR-0089)."""

    strategy: SavedStrategyOut = Field(description="What the registry kept.")
    currency: str = Field(description="Its market's: returns are not converted.")
    reproduced: bool = Field(
        description="Its holdout, measured again, gives the figures the registry kept."
    )
    search_end: date | datetime = Field(description="The last bar its search had.")
    in_sample: PortfolioRecordOut = Field(
        description="On the shared sessions up to `formed`, which include the bars that chose it."
    )
    forward: PortfolioRecordOut | None = Field(
        description="On the shared sessions after `formed`, which no search saw; `null` if "
        "there are none yet."
    )
    values: list[Point] = Field(
        description="Its value on each shared session over its value on the first."
    )


class PortfolioHeldOut(ApiModel):
    """The strategies with the capital split between them, each trading its share alone."""

    weights: list[float] = Field(
        description="Each member's share of the capital, in the order of `members`; they add "
        "up to one. Decided on the sessions up to `formed`."
    )
    in_sample: PortfolioRecordOut = Field(description="What they so held did up to `formed`.")
    forward: PortfolioRecordOut | None = Field(
        description="What they did on the sessions after it; `null` if there are none yet."
    )
    effective_bets: float = Field(
        description="`1 / sum(w^2)`: as many as members at equal weight, one when one member "
        "takes everything."
    )
    diversification: float | None = Field(
        description="Weighted volatility of the members over the volatility of the whole, up "
        "to `formed`; `null` without a covariance to measure it on."
    )
    curve: list[Point] = Field(
        description="Its value on each shared session, from one: split on the first session "
        "and again on `formed`, as its two records are."
    )


class SameSourceOut(ApiModel):
    """Two members whose returns move together: one source of return, flagged not dropped."""

    first: int = Field(description="The position of the first in `members`.")
    second: int = Field(description="The position of the second.")
    correlation: float = Field(
        description="Of their returns up to `formed` (either sign is the same source)."
    )


class ChampionPortfolioOut(ApiModel):
    """Saved strategies of several markets held together (ADR-0089).

    Measured when asked, on bars downloaded afresh: the weights are decided up to `formed`
    and judged on the sessions after it, which no search and no weight saw.
    """

    champions: bool = Field(
        description="Whether the members are the champions: the best validated strategy of "
        "each market's latest search that validated one."
    )
    members: list[PortfolioMemberOut]
    sessions: int = Field(description="The sessions on which every market traded.")
    forward_sessions: int = Field(description="The shared sessions after `formed`.")
    formed: date = Field(
        description="The last shared session up to the end of the last search: when the "
        "portfolio could first be formed."
    )
    periods_per_year: float = Field(
        description="Shared sessions in a year: the Sharpe ratios' annualisation."
    )
    threshold: float = Field(
        description="The absolute correlation from which two strategies are the same source."
    )
    correlation: list[list[float | None]] = Field(
        description="Of the members' returns up to `formed`; `null` where a pair cannot be "
        "measured."
    )
    forward_correlation: list[list[float | None]] = Field(
        description="The same after `formed`; empty without sessions after it."
    )
    average_correlation: float | None = Field(
        description="The mean of the pairs measured up to `formed`."
    )
    same_source: list[SameSourceOut] = Field(description="The pairs at or beyond `threshold`.")
    equal: PortfolioHeldOut = Field(description="The members at equal weight: the reference.")
    hrp: PortfolioHeldOut | None = Field(
        description="By hierarchical risk parity; `null` with fewer than 20 returns up to "
        "`formed`, or with a member whose value never moved there."
    )
    held: Literal["hrp", "equal"] = Field(
        description="The way of holding them that `evidence` judges: risk parity, or equal "
        "weight without it."
    )
    evidence: Literal["confirmed", "undecided", "contradicted", "unmeasured"] = Field(
        description="What the sessions after `formed` say of the portfolio `held`, by its PSR."
    )
    confidence: float = Field(description="The PSR that confirms an edge (one minus it refutes).")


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
