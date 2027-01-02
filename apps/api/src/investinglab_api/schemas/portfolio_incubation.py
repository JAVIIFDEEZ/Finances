"""A portfolio's incubation over HTTP: its members fixed now, judged later together (ADR-0090).

Fixing a portfolio keeps each member's strategy, market, costs and share of the capital,
with one policy, stamped with the moment the API received them: the client never sends that
moment. Its verdict runs as a background job on the bars since then: each member trades its
share alone, and the portfolio's joint value on the sessions every market shared faces the
same gate as a strategy (ADR-0074). The policy can only ask more than CryptoWorld's gate.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from investinglab.analytics.search import STRATEGIES
from investinglab.domain.champions import MAX_MEMBERS, MIN_MEMBERS
from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan, PortfolioMember
from investinglab.domain.time import Frequency
from investinglab_api.schemas.backtest import RelativeOut, StrategyIn, StrategyName
from investinglab_api.schemas.common import ApiModel, FiniteFloat, RequestModel
from investinglab_api.schemas.incubation import (
    IncubationCheckCode,
    IncubationCheckOut,
    IncubationEvidenceOut,
    IncubationPolicyIn,
    IncubationPolicyOut,
    IncubationPromiseOut,
)

__all__ = [
    "IncubatedMemberIn",
    "IncubatedMemberOut",
    "IncubatedMemberRecordOut",
    "IncubatedValueOut",
    "PortfolioIncubationIn",
    "PortfolioIncubationJobIn",
    "PortfolioIncubationJobParameters",
    "PortfolioIncubationListOut",
    "PortfolioIncubationOut",
    "PortfolioIncubationVerdictOut",
]


class IncubatedMemberIn(RequestModel):
    """One strategy of the portfolio, on its market with its costs (ADR-0051), and its share."""

    symbol: str = Field(min_length=1, description="`SAN.MC`, `BTC/USDT`...")
    strategy: StrategyIn | StrategyName = Field(
        description="A strategy, or the name of a classic or of the library; it is kept as "
        "its definition."
    )
    weight: FiniteFloat = Field(
        gt=0, le=1, description="Its share of the capital; the shares add up to one."
    )
    frequency: Frequency = Field(
        default=Frequency.DAY_1, description="Its bars: a day or less (the gate reads days)."
    )
    profile: str | None = Field(default=None, description="A cost profile (`XMAD`...).")
    taxable: bool | None = Field(
        default=None, description="Whether purchases pay the market's tax, if not presumed."
    )
    commission_bps: FiniteFloat | None = Field(default=None, ge=0, description="Your broker's.")
    minimum_commission: FiniteFloat | None = Field(default=None, ge=0)
    slippage_bps: FiniteFloat | None = Field(default=None, ge=0)

    def to_member(self) -> PortfolioMember:
        """The core's member, validated again by it.

        Raises:
            DomainError: The member breaks a rule of the core.
        """
        strategy = (
            STRATEGIES[self.strategy].spec
            if isinstance(self.strategy, str)
            else self.strategy.to_spec()
        )
        return PortfolioMember(
            symbol=self.symbol,
            strategy=strategy,
            weight=self.weight,
            frequency=self.frequency,
            profile=self.profile,
            taxable=self.taxable,
            commission_bps=self.commission_bps,
            minimum_commission=self.minimum_commission,
            slippage_bps=self.slippage_bps,
        )


class PortfolioIncubationIn(RequestModel):
    """A portfolio to fix now: its members, the capital split among them and one policy."""

    members: list[IncubatedMemberIn] = Field(
        min_length=MIN_MEMBERS,
        max_length=MAX_MEMBERS,
        description="Each strategy once per market and frequency; their weights add up to one.",
    )
    initial_capital: FiniteFloat = Field(
        default=10_000.0, gt=0, description="The notional split among them by their weights."
    )
    policy: IncubationPolicyIn = Field(default_factory=IncubationPolicyIn)

    def to_plan(self) -> PortfolioIncubationPlan:
        """What is fixed, validated again by the core.

        Raises:
            DomainError: A member or the plan breaks a rule of the core.
        """
        return PortfolioIncubationPlan(
            members=tuple(member.to_member() for member in self.members),
            initial_capital=self.initial_capital,
            policy=self.policy.to_policy(),
        )


class IncubatedMemberOut(ApiModel):
    """One strategy of the portfolio as it was fixed."""

    symbol: str
    frequency: Frequency
    strategy: StrategyIn = Field(description="Its definition, as it was fixed.")
    definition_hash: str = Field(description="Identifies the strategy (CryptoWorld's hash).")
    name: str | None = Field(
        description="Its name in the library when the definition is one of them; `null` if not."
    )
    weight: float = Field(description="Its share of the capital.")
    profile: str | None
    taxable: bool | None
    commission_bps: float | None
    minimum_commission: float | None
    slippage_bps: float | None

    def to_member(self) -> PortfolioMember:
        """The core's member."""
        return PortfolioMember(
            symbol=self.symbol,
            strategy=self.strategy.to_spec(),
            weight=self.weight,
            frequency=self.frequency,
            profile=self.profile,
            taxable=self.taxable,
            commission_bps=self.commission_bps,
            minimum_commission=self.minimum_commission,
            slippage_bps=self.slippage_bps,
        )


class PortfolioIncubationOut(ApiModel):
    """A portfolio as it was fixed: it is judged on exactly this, from ``fixed_at``."""

    id: UUID
    definition_hash: str = Field(
        description="Identifies the portfolio by its members and weights, in any order: "
        "fixing it again, even with other costs or capital, returns this one."
    )
    members: list[IncubatedMemberOut]
    initial_capital: float
    policy: IncubationPolicyOut
    fixed_at: datetime = Field(
        description="When the API received it: only the bars that open from then count."
    )

    def to_plan(self) -> PortfolioIncubationPlan:
        """The core's plan."""
        return PortfolioIncubationPlan(
            members=tuple(member.to_member() for member in self.members),
            initial_capital=self.initial_capital,
            policy=self.policy.to_policy(),
        )


class PortfolioIncubationListOut(ApiModel):
    """Every portfolio the owner has fixed, from the most recently fixed."""

    portfolios: list[PortfolioIncubationOut]


class IncubatedValueOut(ApiModel):
    """The portfolio's value over its capital at the end of a shared session."""

    session: date
    value: float


class IncubatedMemberRecordOut(ApiModel):
    """What one member did forward with its share, alone; it is not gated."""

    symbol: str
    weight: float
    trades: int = Field(description="Trades it closed since (one still open does not count).")
    realized_pnl: float = Field(description="Their result, net of costs, in `currency`.")
    total_return: float | None = Field(
        description="Its equity's change since it was fixed, over its share, from its daily "
        "returns; `null` before its first."
    )
    observations: int = Field(description="Its daily returns.")
    currency: str | None
    decayed_at: date | datetime | None = Field(
        description="First bar at which it decayed alone; `null` if it has not."
    )
    last_bar: date | datetime | None


class PortfolioIncubationVerdictOut(ApiModel):
    """Whether a portfolio has earned real money, with each check and what is missing for it."""

    portfolio: PortfolioIncubationOut
    judged_at: datetime = Field(description="When it was judged: the bars up to then count.")
    last_session: date | None = Field(
        description="The last session every market shared: the record is as of it; `null` "
        "before the first."
    )
    incubated: bool = Field(description="Every requirement is met.")
    checks: list[IncubationCheckOut] = Field(description="Each requirement, in order.")
    missing: list[IncubationCheckCode] = Field(description="The requirements not met.")
    days_running: float = Field(description="Days since it was fixed.")
    sessions: int = Field(description="Sessions every market shared since it was fixed.")
    periods_per_year: float = Field(
        description="Shared sessions in a year: the fewest of its markets'."
    )
    total_return: float | None = Field(
        description="Its joint value's change since it was fixed; `null` before a session."
    )
    trades: int = Field(description="Trades its members closed since.")
    realized_pnl: float = Field(
        description="Their result, net of costs, each in its market's currency, added up."
    )
    currency: str | None = Field(
        description="The currency every member shares; `null` when they do not (each "
        "member's result is in its own, as if hedged)."
    )
    decayed_at: date | None = Field(
        description="First shared session at which the portfolio decayed; `null` if not."
    )
    days_remaining: float = Field(description="Days still to run before the least time is met.")
    trades_remaining: int = Field(description="Trades still to close before the least number.")
    statistical: IncubationEvidenceOut
    promise: IncubationPromiseOut | None = Field(
        default=None,
        description="Its joint value against its members' backtests before it was fixed, joined "
        "on the sessions they shared, not gated (ADR-0096); `null` without them or too few "
        "sessions to compare.",
    )
    relative: RelativeOut | None = Field(
        default=None,
        description="Its joint value against holding each member's instrument with its weight "
        "over the same sessions, not gated (ADR-0096); `null` with too few sessions.",
    )
    value: list[IncubatedValueOut] = Field(
        description="Its value over its capital at the end of each shared session."
    )
    members: list[IncubatedMemberRecordOut] = Field(
        description="What each member did alone, in the order they were fixed."
    )


class PortfolioIncubationJobIn(RequestModel):
    """Which portfolio to judge now."""

    portfolio_id: UUID


class PortfolioIncubationJobParameters(ApiModel):
    """What a verdict job judges: the portfolio as it was fixed, read when it was submitted."""

    portfolio: PortfolioIncubationOut
    family: int = Field(
        default=1,
        ge=1,
        description="Portfolios its owner had fixed when the verdict was asked for, this one "
        "included: it is judged among them (ADR-0092).",
    )
