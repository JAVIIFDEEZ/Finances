"""The retest cascade of a strategy over HTTP: what its result depends on (ADR-0063).

The request is a backtest's, with how many histories with noise; the answer is the backtest,
whether it survives, each retest as passed, failed or unmeasured, and each one's figures. A
retest that could not measure is ``null``, never a pass. A run where the strategy never
traded has no Sharpe ratio: ``null`` in its list, and it is not positive.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from investinglab_api.schemas.backtest import BacktestIn, BacktestOut
from investinglab_api.schemas.common import ApiModel

__all__ = [
    "MAX_NOISE_RUNS",
    "LaterStartOut",
    "NoiseRetestOut",
    "ParameterSensitivityOut",
    "RegimeResultOut",
    "RetestCheckOut",
    "RetestsIn",
    "RetestsOut",
    "SkippedTradesOut",
    "StartingBarOut",
    "TemporalStabilityOut",
    "VolatilityRegimesOut",
]

MAX_NOISE_RUNS = 50
"""Most histories with noise a request may ask for: each is a backtest."""

type RetestCode = Literal[
    "noise", "starting_bar", "skipped_trades", "parameter_sensitivity", "temporal_stability"
]
type RegimeCode = Literal["calm", "normal", "turbulent"]


class RetestsIn(BacktestIn):
    """A backtest, and how many histories with noise to run it on."""

    noise_runs: int = Field(
        default=10, ge=1, le=MAX_NOISE_RUNS, description="Histories with noise: a backtest each."
    )
    seed: int = Field(
        default=42, ge=0, description="Seed of the noise, of the trades missed and the neighbours."
    )


class RetestCheckOut(ApiModel):
    """One retest: passed, failed, or `null` when it could not measure."""

    retest: RetestCode
    passed: bool | None


class NoiseRetestOut(ApiModel):
    """The strategy on its history with noise on the prices."""

    observed: float = Field(description="Annualised Sharpe ratio on the history as it was.")
    sharpes: list[float | None] = Field(
        description="On each history with noise; `null` where it never traded."
    )
    positive: float = Field(description="Share of the histories with a positive Sharpe ratio.")
    mean: float | None
    median: float | None
    p5: float | None = Field(description="Fifth percentile of the Sharpe ratios.")
    degradation: float | None = Field(
        description="What the noise takes: (observed - median) / |observed|."
    )
    amplitude: float = Field(description="Standard deviation of a price's noise, in its currency.")
    fraction: float = Field(description="The noise as a share of the mean range of a bar.")
    threshold: float = Field(description="Share of positive histories it needs to pass.")


class LaterStartOut(ApiModel):
    """The strategy with its history started later."""

    offset: int = Field(description="Bars the history starts later by (0: as it is).")
    sharpe: float | None = Field(description="Annualised Sharpe ratio; `null`: never traded.")


class StartingBarOut(ApiModel):
    """The strategy from later starts of its history."""

    starts: list[LaterStartOut]
    positive: float = Field(description="Share of the starts with a positive Sharpe ratio.")
    mean: float | None
    deviation: float | None = Field(description="Standard deviation of the Sharpe ratios.")
    worst: float | None
    threshold: float = Field(description="Share of positive starts it needs to pass.")


class SkippedTradesOut(ApiModel):
    """The strategy's trades with a share of them missed at random, many times."""

    trades: int
    kept: int = Field(description="Trades kept in each run.")
    runs: int
    total: float = Field(description="Sum of the returns of every trade.")
    median: float = Field(description="Median sum of the trades kept.")
    p5: float = Field(description="Fifth percentile of the sums of the trades kept.")
    profitable: float = Field(description="Share of the runs that still made money.")
    threshold: float = Field(description="Share of profitable runs it needs to pass.")


class ParameterSensitivityOut(ApiModel):
    """The strategy against its neighbours: the same with its numbers moved a little."""

    observed: float = Field(description="Its annualised Sharpe ratio.")
    sharpes: list[float | None] = Field(description="Each neighbour's; `null`: never traded.")
    rejected: int = Field(description="Neighbours the backtest refused: not tested.")
    positive: float = Field(description="Share of the neighbours with a positive Sharpe ratio.")
    mean: float | None
    deviation: float | None
    p5: float | None
    degradation: float | None = Field(
        description="Drop of the median neighbour: (observed - median) / |observed|."
    )
    threshold: float = Field(description="Share of positive neighbours it needs to pass.")


class TemporalStabilityOut(ApiModel):
    """The strategy's profit in equal periods of its history."""

    profits: list[float] = Field(description="Compounded return of each period, in order.")
    positive: int = Field(description="Periods that made money.")
    concentration: float | None = Field(
        description="Share of the profitable periods' gains the best one made; `null`: none."
    )
    best: int = Field(description="Position of the best period (0: the first).")
    worst: int = Field(description="Position of the worst period (0: the first).")
    stable: bool


class RegimeResultOut(ApiModel):
    """The strategy's result in the bars of one volatility regime."""

    regime: RegimeCode
    bars: int
    share: float = Field(description="Its share of the traded bars with a regime.")
    mean: float | None = Field(description="Mean return of a bar.")
    total: float | None = Field(description="Compounded return of its bars.")
    sharpe: float | None = Field(description="Mean over deviation of a bar, not annualised.")


class VolatilityRegimesOut(ApiModel):
    """The volatility regime of the series' bars, and the strategy in each."""

    current: RegimeCode = Field(description="The regime of the last bar.")
    calm_below: float = Field(description="Realised volatility under which a bar is calm.")
    turbulent_above: float = Field(description="Above which it is turbulent.")
    switches: int = Field(description="Changes of regime from one bar to the next.")
    by_regime: list[RegimeResultOut] | None = Field(
        description="The strategy in each regime; `null` without a result."
    )


class RetestsOut(ApiModel):
    """Every retest of a strategy, and whether it survives them (ADR-0063)."""

    backtest: BacktestOut
    survived: bool | None = Field(
        description="`false` if it failed one; `null` if none failed but one could not measure."
    )
    checks: list[RetestCheckOut] = Field(
        description="Each retest, in the order the cascade runs them."
    )
    noise: NoiseRetestOut | None
    starting_bar: StartingBarOut | None
    skipped: SkippedTradesOut | None = Field(description="`null` with fewer than five trades.")
    sensitivity: ParameterSensitivityOut | None
    stability: TemporalStabilityOut | None
    regimes: VolatilityRegimesOut | None = Field(description="`null` with too few bars.")
