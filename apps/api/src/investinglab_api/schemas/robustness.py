"""The robustness of a strategy over HTTP: every control, its figures and the verdict.

The request is a backtest's, with a budget (ADR-0055); the answer is the backtest, the score
and the verdict, what each control found (as codes the web translates) and each control's
figures. What could not be measured is ``null``, never a zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import ConfigDict, Field

from investinglab.analytics.validation import CRYPTOWORLD
from investinglab_api.schemas.backtest import BacktestIn, BacktestOut
from investinglab_api.schemas.common import ApiModel

__all__ = [
    "BiasOut",
    "BootstrapOut",
    "BudgetOut",
    "DeflatedOut",
    "DriftOut",
    "FoldOut",
    "LuckOut",
    "OverfittingOut",
    "PermutationOut",
    "RobustnessIn",
    "RobustnessOut",
    "VerdictOut",
    "WalkForwardOut",
]

type Preset = Literal["fast", "balanced", "thorough"]
type FindingCode = Literal[
    "lookahead",
    "high_pbo",
    "low_pbo",
    "low_dsr",
    "solid_dsr",
    "low_walk_forward",
    "consistent_walk_forward",
    "not_significant",
    "significant",
    "unlikely_profit",
    "recursive_instability",
]
type ComponentCode = Literal["pbo", "dsr", "walk_forward", "bootstrap", "permutation"]

_CRYPTOWORLD_WEIGHTS: dict[ComponentCode, float] = {
    c.value: w for c, w in CRYPTOWORLD.weights.items()
}


class RobustnessIn(BacktestIn):
    """A backtest and how much to compute of each robustness control."""

    preset: Preset = Field(
        default="balanced",
        description="`fast`, `balanced` or `thorough`: from tens to hundreds of backtests.",
    )


class VerdictOut(ApiModel):
    """The score, the verdict and what decided them."""

    # The defaults read verdicts stored before the calibration; a response always has them.
    model_config = ConfigDict(frozen=True, json_schema_serialization_defaults_required=True)

    score: int = Field(ge=0, le=100)
    verdict: Literal["robust", "fragile", "overfit"]
    weaknesses: list[FindingCode] = Field(description="What failed, the most important first.")
    strengths: list[FindingCode]
    components: dict[ComponentCode, float] = Field(
        description="Each control measured, from 0 to 1, before the weights."
    )
    # A verdict stored before the calibration (ADR-0058) was given with CryptoWorld's policy.
    policy: Literal["calibrated", "cryptoworld"] = Field(
        default="cryptoworld", description="The weights and thresholds that judged it."
    )
    weights: dict[ComponentCode, float] = Field(
        default_factory=lambda: dict(_CRYPTOWORLD_WEIGHTS),
        description="Weight of each control in the score (sum 1).",
    )
    robust_from: int = Field(
        default=CRYPTOWORLD.robust_from, description="The lowest score that is robust."
    )
    fragile_from: int = Field(
        default=CRYPTOWORLD.fragile_from, description="The lowest score that is fragile."
    )


class OverfittingOut(ApiModel):
    """The probability of backtest overfitting (CSCV)."""

    pbo: float
    partitions: int
    combinations: int
    configurations: int


class LuckOut(ApiModel):
    """The best Sharpe ratio a number of trials without edge are expected to show."""

    trials: int
    sharpe: float = Field(description="Their expected best Sharpe ratio, annualised.")


class DeflatedOut(ApiModel):
    """The deflated Sharpe ratio."""

    dsr: float = Field(description="Probability that the Sharpe ratio beats the search's luck.")
    sharpe: float = Field(description="Per-period Sharpe ratio of the strategy.")
    threshold: float = Field(description="Expected best per-period Sharpe of the trials.")
    trials: int
    sampled: int = Field(description="Trials whose returns gave the variance.")
    annualised_sharpe: float = Field(
        description="The strategy's Sharpe ratio, annualised as the backtest's."
    )
    annualised_threshold: float = Field(
        description="The trials' expected best Sharpe ratio without edge, annualised."
    )
    curve: list[LuckOut] = Field(
        description="The expected best annualised Sharpe ratio of n trials without edge, for "
        "n from 1 to `trials` spaced logarithmically: the luck the search alone explains."
    )


class FoldOut(ApiModel):
    """One cut of the walk-forward."""

    test_start: date | datetime
    test_end: date | datetime
    in_sample: float | None = Field(description="Annualised Sharpe before the cut.")
    out_of_sample: float | None = Field(description="Annualised Sharpe of the test.")


class WalkForwardOut(ApiModel):
    """The strategy, fixed, before and after each cut of its history."""

    efficiency: float | None = Field(description="Out-of-sample over in-sample Sharpe.")
    in_sample_sharpe: float | None
    out_of_sample_sharpe: float | None
    folds: list[FoldOut]


class BootstrapOut(ApiModel):
    """The trades resampled with replacement."""

    simulations: int
    profit_share: float
    return_p5: float
    return_p50: float
    return_p95: float
    drawdown_p50: float
    drawdown_p95: float


class PermutationOut(ApiModel):
    """The strategy on shuffles of its bars."""

    observed: float | None = Field(description="Annualised Sharpe on the history as it was.")
    p_value: float | None
    percentile: float | None = Field(
        description="Share of the shuffles it beat, from 0 to 1; `null`: it never traded."
    )
    permutations: int
    untraded: int = Field(description="Shuffles where it never traded.")
    null: list[float] = Field(
        description="The annualised Sharpe ratio of each shuffle where it traded, sorted: its "
        "null distribution (with rivals, the best of them on each shuffle)."
    )


class DriftOut(ApiModel):
    """How far an indicator moves when its history starts later."""

    indicator: str
    max_drift: float | None
    unstable: bool | None


class BiasOut(ApiModel):
    """Whether the signals read the future and the indicators their start."""

    leaky: bool | None = Field(description="`null`: nothing could be checked.")
    checked: int
    leaks: int
    unstable: bool | None
    drift: list[DriftOut]


class BudgetOut(ApiModel):
    """What each control computed."""

    preset: Preset
    neighbours: int
    permutations: int
    simulations: int
    splits: int
    seed: int


class RobustnessOut(ApiModel):
    """Every robustness control of a strategy, and the verdict they give (ADR-0055)."""

    backtest: BacktestOut
    verdict: VerdictOut
    trials: Literal["search", "neighbours"] = Field(
        description="Where the PBO's and the deflated Sharpe's configurations came from: "
        "`neighbours` measure sensitivity to the parameters, not a search's selection."
    )
    overfitting: OverfittingOut | None
    deflated: DeflatedOut | None
    walk_forward: WalkForwardOut
    bootstrap: BootstrapOut | None
    permutation: PermutationOut
    bias: BiasOut
    budget: BudgetOut
