"""Incubation over HTTP: a strategy fixed now, judged later on what it did since (ADR-0075).

Fixing a strategy keeps its definition, its market, its costs and its policy, stamped with the
moment the API received them: the client never sends that moment. Its verdict runs as a
background job on the bars since then (ADR-0074), with each requirement met or not and what
is still missing for it. The policy can only ask more than CryptoWorld's gate; the bounds of
each field below are that floor.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from investinglab.analytics.search import STRATEGIES
from investinglab.domain.incubation import DecayRule, IncubationPlan, IncubationPolicy
from investinglab.domain.time import Frequency
from investinglab_api.schemas.backtest import RelativeOut, StrategyIn, StrategyName
from investinglab_api.schemas.common import ApiModel, FiniteFloat, RequestModel

__all__ = [
    "MAX_BENCHMARK_SHARPE",
    "MAX_MIN_DAYS",
    "MAX_MIN_TRADES",
    "IncubationCheckCode",
    "IncubationCheckOut",
    "IncubationEvidenceOut",
    "IncubationIn",
    "IncubationJobIn",
    "IncubationJobParameters",
    "IncubationListOut",
    "IncubationOut",
    "IncubationPolicyIn",
    "IncubationPolicyOut",
    "IncubationPromiseOut",
    "IncubationVerdictOut",
]

_FLOOR = IncubationPolicy()
"""CryptoWorld's gate: what an incubation asks at least."""

MAX_MIN_DAYS = 3_650.0
"""Most days a policy may ask a strategy to run: ten years."""
MAX_MIN_TRADES = 10_000
"""Most closed trades a policy may ask for."""
MAX_BENCHMARK_SHARPE = 10.0
"""Highest annualised Sharpe ratio a policy may ask a strategy to beat."""

type IncubationCheckCode = Literal[
    "min_days", "min_trades", "not_decayed", "profitable", "statistical_edge"
]


class IncubationPolicyIn(RequestModel):
    """What the strategy must show forward; by default, CryptoWorld's gate.

    Each bound is that gate: a policy can wait longer, ask for more trades or more evidence,
    or tolerate less decay, never the other way round. Rejecting a strategy that decayed and
    testing its edge are always on.
    """

    min_days: FiniteFloat = Field(
        default=_FLOOR.min_days,
        ge=_FLOOR.min_days,
        le=MAX_MIN_DAYS,
        description="Days it must run forward.",
    )
    min_trades: int = Field(
        default=_FLOOR.min_trades,
        ge=_FLOOR.min_trades,
        le=MAX_MIN_TRADES,
        description="Trades it must close.",
    )
    require_profitable: bool = Field(
        default=_FLOOR.require_profitable,
        description="Whether its realized result must also be positive.",
    )
    min_psr: FiniteFloat = Field(
        default=_FLOOR.min_psr,
        ge=_FLOOR.min_psr,
        lt=1,
        description="Least probability that its true Sharpe ratio beats the benchmark.",
    )
    benchmark_sharpe: FiniteFloat = Field(
        default=_FLOOR.benchmark_sharpe,
        ge=_FLOOR.benchmark_sharpe,
        le=MAX_BENCHMARK_SHARPE,
        description="Annualised Sharpe ratio to beat; 0 asks whether there is an edge.",
    )
    decay_min_trades: int = Field(
        default=_FLOOR.decay.min_trades,
        ge=0,
        le=_FLOOR.decay.min_trades,
        description="Closed trades from which a fall counts as decay.",
    )
    max_drawdown: FiniteFloat = Field(
        default=_FLOOR.decay.max_drawdown,
        gt=0,
        le=_FLOOR.decay.max_drawdown,
        description="Fall from its highest equity that counts as decay (0.2 is 20 %).",
    )
    max_loss: FiniteFloat = Field(
        default=_FLOOR.decay.max_loss,
        gt=0,
        le=_FLOOR.decay.max_loss,
        description="Loss of the initial capital that counts as decay (0.1 is 10 %).",
    )

    def to_policy(self) -> IncubationPolicy:
        """The core's policy."""
        return IncubationPolicy(
            min_days=self.min_days,
            min_trades=self.min_trades,
            require_profitable=self.require_profitable,
            min_psr=self.min_psr,
            benchmark_sharpe=self.benchmark_sharpe,
            decay=DecayRule(
                min_trades=self.decay_min_trades,
                max_drawdown=self.max_drawdown,
                max_loss=self.max_loss,
            ),
        )


class IncubationIn(RequestModel):
    """A strategy to fix now, on one symbol, with the costs of its market (ADR-0051)."""

    symbol: str = Field(min_length=1, description="`SAN.MC`, `BTC/USDT`...")
    strategy: StrategyIn | StrategyName = Field(
        description="A strategy, or the name of a classic or of the library; it is kept as "
        "its definition, so a later change in the library does not change it."
    )
    frequency: Frequency = Field(
        default=Frequency.DAY_1, description="Its bars: a day or less (the gate reads days)."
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
    policy: IncubationPolicyIn = Field(default_factory=IncubationPolicyIn)

    def to_plan(self) -> IncubationPlan:
        """What is fixed: the strategy as its definition, validated again by the core.

        Raises:
            DomainError: The strategy or the plan breaks a rule of the core.
        """
        strategy = (
            STRATEGIES[self.strategy].spec
            if isinstance(self.strategy, str)
            else self.strategy.to_spec()
        )
        return IncubationPlan(
            symbol=self.symbol,
            strategy=strategy,
            frequency=self.frequency,
            profile=self.profile,
            taxable=self.taxable,
            commission_bps=self.commission_bps,
            minimum_commission=self.minimum_commission,
            slippage_bps=self.slippage_bps,
            initial_capital=self.initial_capital,
            policy=self.policy.to_policy(),
        )


class IncubationPolicyOut(ApiModel):
    """What the strategy must show forward, as it was fixed.

    Rejecting a strategy that decayed and testing its edge are always on.
    """

    min_days: float
    min_trades: int
    require_profitable: bool
    min_psr: float
    benchmark_sharpe: float
    decay_min_trades: int
    max_drawdown: float
    max_loss: float

    def to_policy(self) -> IncubationPolicy:
        """The core's policy."""
        return IncubationPolicy(
            min_days=self.min_days,
            min_trades=self.min_trades,
            require_profitable=self.require_profitable,
            min_psr=self.min_psr,
            benchmark_sharpe=self.benchmark_sharpe,
            decay=DecayRule(
                min_trades=self.decay_min_trades,
                max_drawdown=self.max_drawdown,
                max_loss=self.max_loss,
            ),
        )


class IncubationOut(ApiModel):
    """A strategy as it was fixed: it is judged on exactly this, from ``fixed_at``."""

    id: UUID
    symbol: str
    frequency: Frequency
    strategy: StrategyIn = Field(description="Its definition, as it was fixed.")
    definition_hash: str = Field(description="Identifies the strategy (CryptoWorld's hash).")
    name: str | None = Field(
        description="Its name in the library when the definition is one of them; `null` if not."
    )
    profile: str | None
    taxable: bool | None
    commission_bps: float | None
    minimum_commission: float | None
    slippage_bps: float | None
    initial_capital: float
    policy: IncubationPolicyOut
    fixed_at: datetime = Field(
        description="When the API received it: only the bars that open from then count."
    )

    def to_plan(self) -> IncubationPlan:
        """The core's plan."""
        return IncubationPlan(
            symbol=self.symbol,
            strategy=self.strategy.to_spec(),
            frequency=self.frequency,
            profile=self.profile,
            taxable=self.taxable,
            commission_bps=self.commission_bps,
            minimum_commission=self.minimum_commission,
            slippage_bps=self.slippage_bps,
            initial_capital=self.initial_capital,
            policy=self.policy.to_policy(),
        )


class IncubationListOut(ApiModel):
    """Every strategy the owner has fixed, from the most recently fixed."""

    incubations: list[IncubationOut]


class IncubationCheckOut(ApiModel):
    """One requirement of the gate, met or not."""

    check: IncubationCheckCode
    met: bool


class IncubationEvidenceOut(ApiModel):
    """Whether the daily equity since it was fixed supports an edge."""

    passes: bool = Field(description="Its PSR reaches the policy's; `false` without one.")
    psr: float | None = Field(
        description="Probability that its true Sharpe ratio beats the benchmark; `null` with "
        "too few daily returns or degenerate ones."
    )
    observations: int = Field(description="Daily returns measured.")
    short: bool = Field(description="Too few daily returns to test at all.")
    min_psr: float
    benchmark_sharpe: float
    min_track_record: int | None = Field(
        description="Daily returns it would take in all, at the Sharpe ratio observed, to reach "
        "`required_psr`; `null` when none would."
    )
    days_remaining: int | None = Field(
        description="Of those, the ones still missing; `null` without a figure or beyond the "
        "horizon."
    )
    beyond_horizon: bool = Field(description="At this pace it would take more than a year.")
    family: int = Field(
        ge=1,
        description="Records it was chosen among, itself included: for a portfolio, every one "
        "its owner had fixed when the verdict was asked for (ADR-0092); 1 for a strategy.",
    )
    required_psr: float = Field(
        description="The PSR it must reach: `min_psr`, raised for its family so that the family "
        "asks `min_psr` (Šidák: `min_psr ** (1 / family)`)."
    )


class IncubationPromiseOut(ApiModel):
    """Its forward record against the backtest it had before it was fixed (ADR-0095)."""

    backtest_start: date | datetime = Field(
        description="First bar its backtest before it was fixed traded."
    )
    backtest_end: date | datetime = Field(description="Its last bar: before it was fixed.")
    backtest_sharpe: float = Field(description="That backtest's annualised Sharpe ratio (daily).")
    forward_sharpe: float = Field(description="Its record's since it was fixed.")
    low: float = Field(
        description="Lower end of where the forward Sharpe ratio would fall, at the lengths "
        "measured, had it kept its backtest's."
    )
    high: float = Field(description="Upper end of that band.")
    z: float = Field(description="The gap over its standard error (both records' errors).")
    p_below: float = Field(
        description="One-sided: the probability of a forward Sharpe ratio this low, or lower, "
        "had it kept its backtest's."
    )
    below: bool = Field(description="Below its backtest beyond noise (`p_below` < 0.05).")
    retention: float | None = Field(
        description="The forward Sharpe ratio over the backtest's; `null` unless the backtest's "
        "is positive."
    )
    confidence: float = Field(description="The band's level.")
    backtest_observations: int = Field(description="Daily returns of the backtest.")
    forward_observations: int = Field(description="Daily returns since it was fixed.")


class IncubationVerdictOut(ApiModel):
    """Whether a strategy has earned real money, with each check and what is missing for it."""

    incubation: IncubationOut
    judged_at: datetime = Field(description="When it was judged: the bars up to then count.")
    last_bar: date | datetime | None = Field(
        description="The last bar it was judged on: the record is as of that bar; `null` "
        "without bars."
    )
    incubated: bool = Field(description="Every requirement is met.")
    checks: list[IncubationCheckOut] = Field(description="Each requirement, in order.")
    missing: list[IncubationCheckCode] = Field(description="The requirements not met.")
    days_running: float = Field(description="Days since it was fixed.")
    trades: int = Field(description="Trades it closed since (one still open does not count).")
    realized_pnl: float = Field(description="Their result, net of costs, in `currency`.")
    currency: str | None = Field(
        description="The instrument's currency (ISO 4217), the result's; `null` when unknown."
    )
    decayed_at: date | datetime | None = Field(
        description="First bar at which it decayed; `null` if it has not."
    )
    days_remaining: float = Field(description="Days still to run before the least time is met.")
    trades_remaining: int = Field(description="Trades still to close before the least number.")
    statistical: IncubationEvidenceOut
    promise: IncubationPromiseOut | None = Field(
        default=None,
        description="Its record against its backtest before it was fixed, not gated "
        "(ADR-0095); `null` without that backtest or too few daily returns to compare.",
    )
    relative: RelativeOut | None = Field(
        default=None,
        description="Its record against holding the instrument over the same bars, not gated "
        "(ADR-0094, ADR-0095); `null` with too few bars.",
    )


class IncubationJobIn(RequestModel):
    """Which incubation to judge now."""

    incubation_id: UUID


class IncubationJobParameters(ApiModel):
    """What a verdict job judges: the incubation as it was fixed, read when it was submitted."""

    incubation: IncubationOut
