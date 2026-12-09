"""Markdown report of a strategy's robustness (``StrategyRobustness.report()``, ADR-0055).

The verdict first, with why: each finding phrased with its own figure. Then the Sharpe
ratio with its uncertainty and the number of configurations it was chosen among, next to
it; where the PBO and the deflated Sharpe came from; every control with its figure and its
part of the score; and how the score is weighed. The texts are CryptoWorld's verdict made
bilingual; the figures are never rounded before they are written.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Final

from investinglab.analytics.validation import Component, Finding, Verdict
from investinglab.domain.robustness import TrialSource
from investinglab.reporting.i18n import MISSING, Language, Translator
from investinglab.reporting.markdown import Align, MarkdownBuilder

if TYPE_CHECKING:
    from investinglab.domain.robustness import StrategyRobustness
    from investinglab.reporting.markdown import MarkdownReport

__all__ = ["METHOD_NOTES", "build_robustness_report"]

METHOD_NOTES: Final = (
    "robustness_score",
    "verdict_calibration",
    "sharpe_interval",
    "pbo",
    "deflated_sharpe",
    "walk_forward",
    "trade_bootstrap",
    "permutation",
    "lookahead",
    "recursive_drift",
)
"""The notes of the methodology catalogue that explain the report's figures, in its order."""


def _percentile_rank(percentile: float) -> int:
    """A percentile from 0 to 100, rounded down: one a shuffle beat never reads as 100."""
    return math.floor(percentile * 100 + 1e-9)


def _worst_drift(robustness: StrategyRobustness) -> tuple[str, float] | None:
    """The indicator that drifts most, with its drift (``None`` if none was measured)."""
    measured = [
        (name, drift.max_drift)
        for name, drift in robustness.bias.drift.items()
        if drift.max_drift is not None
    ]
    return max(measured, key=lambda item: item[1]) if measured else None


def _figures(robustness: StrategyRobustness, tr: Translator) -> dict[Finding, dict[str, str]]:
    """The figures each finding is phrased with."""
    overfit, deflated, bootstrap = robustness.overfitting, robustness.deflated, robustness.bootstrap
    lookahead = robustness.bias.lookahead
    worst = _worst_drift(robustness)
    pbo = {"pbo": tr.percent(None if overfit is None else overfit.pbo, 0)}
    dsr = {"dsr": tr.number(None if deflated is None else deflated.dsr, 2)}
    walk = {"efficiency": tr.number(robustness.walk_forward.efficiency, 2)}
    p_value = {"p": tr.number(robustness.permutation.p_value, 3)}
    return {
        Finding.LOOKAHEAD: {
            "leaks": tr.integer(len(lookahead.leaks)),
            "checked": tr.integer(lookahead.checked),
        },
        Finding.HIGH_PBO: pbo,
        Finding.LOW_PBO: pbo,
        Finding.LOW_DSR: dsr,
        Finding.SOLID_DSR: dsr,
        Finding.LOW_WALK_FORWARD: walk,
        Finding.CONSISTENT_WALK_FORWARD: walk,
        Finding.NOT_SIGNIFICANT: p_value,
        Finding.SIGNIFICANT: p_value,
        Finding.UNLIKELY_PROFIT: {
            "share": tr.percent(None if bootstrap is None else bootstrap.profit_share, 0)
        },
        Finding.RECURSIVE_INSTABILITY: {
            "indicator": MISSING if worst is None else worst[0],
            "drift": tr.percent(None if worst is None else worst[1], 0),
        },
    }


def _finding(finding: Finding, robustness: StrategyRobustness, tr: Translator) -> str:
    """A finding phrased with its figure."""
    return tr.text(f"finding.{finding}", **_figures(robustness, tr)[finding])


def _explanation(robustness: StrategyRobustness, tr: Translator) -> str:
    """CryptoWorld's explanation of the verdict, with the findings that decided it."""
    verdict = robustness.verdict
    weaknesses = [_finding(f, robustness, tr) for f in verdict.weaknesses]
    strengths = [_finding(f, robustness, tr) for f in verdict.strengths]
    if verdict.verdict is Verdict.ROBUST:
        if not strengths:
            return tr.text("robustness.explain.robust_bare")
        joined = tr.text("robustness.and").join(strengths[:2])
        return tr.text("robustness.explain.robust", strengths=joined)
    key = f"robustness.explain.{verdict.verdict}"
    if not weaknesses:
        return tr.text(f"{key}_bare")
    return tr.text(key, weakness=weaknesses[0])


def _controls(robustness: StrategyRobustness, tr: Translator) -> list[tuple[str, str, str, str]]:
    """Each control: its name, its figure, its part of the score and its weight."""
    parts, weights = robustness.verdict.components, robustness.verdict.policy.weights

    def scored(component: Component) -> tuple[str, str]:
        part = parts.get(component)
        return (
            MISSING if part is None else tr.integer(round(part * 100)),
            tr.percent(weights[component], 0),
        )

    overfit, deflated = robustness.overfitting, robustness.deflated
    walk, bootstrap = robustness.walk_forward, robustness.bootstrap
    permutation, lookahead = robustness.permutation, robustness.bias.lookahead
    worst = _worst_drift(robustness)
    return [
        (
            tr.text("robustness.control.pbo"),
            MISSING
            if overfit is None
            else tr.text(
                "robustness.figure.pbo",
                pbo=tr.percent(overfit.pbo, 0),
                combinations=tr.integer(overfit.combinations),
                configurations=tr.integer(overfit.configurations),
            ),
            *scored(Component.PBO),
        ),
        (
            tr.text("robustness.control.dsr"),
            MISSING
            if deflated is None
            else tr.text(
                "robustness.figure.dsr",
                dsr=tr.number(deflated.dsr, 2),
                trials=tr.integer(deflated.trials),
            ),
            *scored(Component.DSR),
        ),
        (
            tr.text("robustness.control.walk_forward"),
            MISSING
            if walk.efficiency is None
            else tr.text(
                "robustness.figure.walk_forward",
                efficiency=tr.number(walk.efficiency, 2),
                inside=tr.number(walk.in_sample_sharpe, 2),
                outside=tr.number(walk.out_of_sample_sharpe, 2),
                folds=tr.integer(len(walk.folds)),
            ),
            *scored(Component.WALK_FORWARD),
        ),
        (
            tr.text("robustness.control.bootstrap"),
            MISSING
            if bootstrap is None
            else tr.text(
                "robustness.figure.bootstrap",
                share=tr.percent(bootstrap.profit_share, 0),
                simulations=tr.integer(bootstrap.simulations),
            ),
            *scored(Component.BOOTSTRAP),
        ),
        (
            tr.text("robustness.control.permutation"),
            MISSING
            if permutation.p_value is None or permutation.percentile is None
            else tr.text(
                "robustness.figure.permutation",
                p=tr.number(permutation.p_value, 3),
                percentile=tr.integer(_percentile_rank(permutation.percentile)),
                permutations=tr.integer(permutation.permutations),
            ),
            *scored(Component.PERMUTATION),
        ),
        (
            tr.text("robustness.control.lookahead"),
            MISSING
            if lookahead.checked == 0
            else tr.text(
                "robustness.figure.lookahead",
                leaks=tr.integer(len(lookahead.leaks)),
                checked=tr.integer(lookahead.checked),
            ),
            MISSING,
            MISSING,
        ),
        (
            tr.text("robustness.control.drift"),
            MISSING
            if worst is None
            else tr.text(
                "robustness.figure.drift", drift=tr.percent(worst[1], 1), indicator=worst[0]
            ),
            MISSING,
            MISSING,
        ),
    ]


def build_robustness_report(
    robustness: StrategyRobustness, *, language: Language | str = Language.ES
) -> MarkdownReport:
    """Write the report of ``robustness`` in ``language`` (``es`` by default)."""
    tr = Translator(language)
    backtest, verdict = robustness.backtest, robustness.verdict
    equity = backtest.equity
    doc = MarkdownBuilder()
    doc.heading(tr.text("robustness.title", symbol=backtest.instrument.symbol), 1)
    doc.paragraph(
        tr.text(
            "robustness.summary",
            hash=MISSING if backtest.strategy is None else backtest.strategy.definition_hash,
            symbol=backtest.instrument.symbol,
            start=tr.date(equity.index[0]),
            end=tr.date(equity.index[-1]),
            bars=tr.integer(len(equity)),
            frequency=tr.frequency(backtest.frequency.value),
        )
    )
    doc.paragraph(
        tr.text(
            "robustness.headline",
            verdict=tr.text(f"robustness.verdict.{verdict.verdict}"),
            score=tr.integer(verdict.score),
        )
        + " "
        + _explanation(robustness, tr)
    )

    doc.heading(tr.text("robustness.section.findings"))
    for title, findings in (
        ("robustness.weaknesses", verdict.weaknesses),
        ("robustness.strengths", verdict.strengths),
    ):
        doc.paragraph(f"**{tr.text(title)}**")
        if findings:
            doc.bullets(_finding(f, robustness, tr) for f in findings)
        else:
            doc.paragraph(tr.text("robustness.none"))

    doc.heading(tr.text("robustness.section.sharpe"))
    trials = robustness.deflated.trials if robustness.deflated is not None else None
    source = "neighbours" if robustness.trials is TrialSource.NEIGHBOURS else "search"
    sharpe = backtest.significance().sharpe
    if sharpe is None:
        doc.paragraph(tr.text("robustness.sharpe.none"))
    else:
        doc.paragraph(
            tr.text(
                f"robustness.sharpe.{source}",
                sharpe=tr.number(sharpe.point, 2),
                low=tr.number(sharpe.low, 2),
                high=tr.number(sharpe.high, 2),
                observations=tr.integer(sharpe.observations),
                trials=tr.integer(trials),
            )
        )
    compared = robustness.overfitting.configurations if robustness.overfitting else None
    if source == "neighbours":  # the strategy itself is one of the configurations compared
        compared = None if compared is None else compared - 1
    doc.note(tr.text(f"robustness.trials.{source}", count=tr.integer(compared)))

    doc.heading(tr.text("robustness.section.controls"))
    doc.table(
        [
            tr.text("robustness.col.control"),
            tr.text("robustness.col.figure"),
            tr.text("robustness.col.part"),
            tr.text("robustness.col.weight"),
        ],
        _controls(robustness, tr),
        align=(Align.LEFT, Align.LEFT, Align.RIGHT, Align.RIGHT),
    )
    policy = robustness.verdict.policy
    doc.heading(tr.text("section.methodology"))
    doc.paragraph(
        tr.text(
            f"robustness.method.{policy.name}",
            robust=tr.integer(policy.robust_from),
            fragile=tr.integer(policy.fragile_from),
        )
    )
    doc.paragraph(tr.text("robustness.notes", notes=", ".join(f"`{key}`" for key in METHOD_NOTES)))
    return doc.build()
