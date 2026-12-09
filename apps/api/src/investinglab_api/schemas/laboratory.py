"""The Laboratory over HTTP: a search for strategies, its gate and its holdout (ADR-0060).

The request is a market's, without a strategy: the Laboratory looks for them. The answer is
every candidate the gate tested, in the order it tested them, with its score in the search,
its robustness controls and verdict, how it traded the holdout and what the holdout's test
said (ADR-0061); and how the search went, generation by generation. What could not be
measured is ``null``, never a zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from investinglab_api.schemas.backtest import MarketIn, StrategyIn
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.robustness import (
    BiasOut,
    BootstrapOut,
    DeflatedOut,
    OverfittingOut,
    PermutationOut,
    Preset,
    VerdictOut,
    WalkForwardOut,
)

__all__ = [
    "CandidateOut",
    "ConfirmationOut",
    "FitnessOut",
    "GenerationOut",
    "LaboratoryIn",
    "LaboratoryOut",
    "LaboratorySettingsOut",
    "TradedOut",
]

type Direction = Literal["long", "short", "both", "auto"]
type Standing = Literal["validated", "candidate", "rejected"]


class LaboratoryIn(MarketIn):
    """A market to search for strategies, and how much to search and test."""

    preset: Preset = Field(
        default="balanced",
        description="`fast`, `balanced` or `thorough`: from hundreds to thousands of backtests.",
    )
    direction: Direction | None = Field(
        default=None,
        description="The side it searches: the preset's (`long`) if left out. `short`, `both` "
        "and `auto` (each strategy's side evolves) need a market that can be sold short.",
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        description="The search's seed: the preset's if left out. The same seed on the same "
        "bars finds the same strategies.",
    )


class FitnessOut(ApiModel):
    """A strategy's score in the search, and every term of it (ADR-0060)."""

    value: float | None = Field(description="The score; `null`: it never traded out of sample.")
    out_of_sample: float | None = Field(
        description="Mean annualised Sharpe ratio of the walk-forward's tests."
    )
    in_sample: float | None = Field(description="Mean annualised Sharpe ratio before each cut.")
    overfit_gap: float = Field(description="What the Sharpe ratio lost out of sample.")
    trades: int
    turnover: float = Field(description="Capital traded over the initial capital.")
    complexity: int = Field(description="Conditions of every block.")
    trade_penalty: float = Field(description="The charge for trading less than the target.")
    turnover_penalty: float
    complexity_penalty: float
    degenerate: bool = Field(description="It traded less than the minimum: three points off.")


class TradedOut(ApiModel):
    """What trading a strategy did over a stretch of the history."""

    start: date | datetime = Field(description="First bar traded.")
    end: date | datetime = Field(description="Last bar traded.")
    total_return: float
    sharpe: float | None = Field(
        description="Annualised, on its returns bar by bar; `null`: it never traded."
    )
    max_drawdown: float | None
    trades: int
    exposure: float = Field(description="Share of the bars with a position open.")


class ConfirmationOut(ApiModel):
    """The holdout's test of a robust candidate (ADR-0061)."""

    observed: float | None = Field(
        description="Annualised Sharpe ratio on the holdout as it was; `null`: no trades."
    )
    p_value: float | None = Field(
        description="Share of the holdout's shuffles where the best of the robust candidates "
        "scores as much; `null`: it never traded the holdout."
    )
    level: float = Field(description="The p-value it has to reach to be validated.")
    percentile: float | None = Field(
        description="Share of the holdout's shuffles it beat, from 0 to 1; `null`: no trades."
    )
    permutations: int
    untraded: int = Field(description="Shuffles where no candidate traded.")
    rivals: int = Field(description="The other robust candidates, tested on every shuffle too.")
    null: list[float] = Field(
        description="The best annualised Sharpe ratio of the robust candidates on each shuffle "
        "where one traded, sorted: the holdout's null distribution."
    )


class CandidateOut(ApiModel):
    """A strategy the gate tested: its search, its controls, its holdout and its standing."""

    strategy: StrategyIn
    definition_hash: str = Field(description="Identifies the strategy (CryptoWorld's hash).")
    standing: Standing = Field(
        description="`validated`: robust, and the holdout confirmed it; `candidate`: robust, "
        "not confirmed; `rejected`: not robust."
    )
    fitness: FitnessOut
    searched: TradedOut = Field(description="Its backtest on the bars the search saw.")
    verdict: VerdictOut
    overfitting: OverfittingOut | None
    deflated: DeflatedOut | None
    walk_forward: WalkForwardOut
    bootstrap: BootstrapOut | None
    permutation: PermutationOut = Field(
        description="Against the search's rivals on shuffles of the bars it saw."
    )
    bias: BiasOut
    holdout: TradedOut = Field(description="Its backtest on the holdout, which nothing saw.")
    confirmation: ConfirmationOut | None = Field(
        description="The holdout's test; `null`: not robust, so not tested."
    )


class GenerationOut(ApiModel):
    """One generation of the search, once scored."""

    round: int = Field(description="The search's round, from 0 (each with a fresh seed).")
    index: int = Field(description="The generation within its round, from 0.")
    best: float | None = Field(description="The best fitness; `null`: none had one.")
    mean: float | None = Field(description="The mean fitness of those that had one.")
    diversity: int = Field(description="Distinct strategies.")
    evaluations: int = Field(description="Distinct strategies scored so far in the round.")
    mutation_rate: float
    hypermutation: bool = Field(description="The mutation rate is raised: the search stalled.")


class LaboratorySettingsOut(ApiModel):
    """How much it searched and tested."""

    preset: Preset
    direction: Direction
    seed: int
    population: int
    generations: int
    islands: int
    restarts: int = Field(description="Most rounds of the search.")
    attempts: int = Field(description="Most candidates each round puts through the gate.")
    finalists: int = Field(description="Robust strategies it stops at.")
    holdout: float = Field(description="Share of the history kept from the search.")
    holdout_level: float
    holdout_permutations: int
    permutations: int = Field(description="Shuffles of the gate's permutation test.")
    splits: int = Field(description="Cuts of the walk-forward, of the fitness and the gate.")
    trials: int = Field(description="Most trials in the sample of the PBO and the deflated Sharpe.")


class LaboratoryOut(ApiModel):
    """What the Laboratory searched, what it tried and what passed (ADR-0060, ADR-0061)."""

    holdout_start: date | datetime = Field(description="First bar of the holdout.")
    tried: int = Field(description="Strategies backtested: the N of the deflated Sharpe.")
    refused: int = Field(description="Strategies the backtest refused (not trials).")
    sampled: int = Field(description="Trials in the sample the PBO and the deflated Sharpe read.")
    rounds: int = Field(description="Rounds the search ran.")
    candidates: list[CandidateOut] = Field(description="In the order the gate tested them.")
    generations: list[GenerationOut]
    settings: LaboratorySettingsOut
