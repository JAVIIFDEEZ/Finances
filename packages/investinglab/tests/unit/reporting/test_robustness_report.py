"""The bilingual report of a strategy's robustness, on SYNTHETIC series (ADR-0055)."""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

import pytest

from investinglab.analytics.search import CLASSICS, Block, Leg, Operator, StrategySpec, Threshold
from investinglab.analytics.validation import (
    CALIBRATED,
    CRYPTOWORLD,
    Finding,
    Lookahead,
    RobustnessVerdict,
    Verdict,
)
from investinglab.domain import (
    PRESETS,
    PermutationTest,
    StrategyRobustness,
    TrialSource,
    backtest_strategy,
    strategy_robustness,
)
from investinglab.reporting.methodology import METHODOLOGY
from investinglab.reporting.robustness_report import METHOD_NOTES
from support.factories import gbm_prices, make_series

SERIES = make_series(gbm_prices(400, sigma=0.3, seed=6), ohlc=True)
FOUND = strategy_robustness(SERIES, CLASSICS["rsi_reversal"], budget=PRESETS["fast"])
RSI = Leg("RSI", {"window": 14})


def _with(
    verdict: Verdict, weaknesses: tuple[Finding, ...] = (), strengths: tuple[Finding, ...] = ()
) -> StrategyRobustness:
    found = RobustnessVerdict(
        score=50,
        verdict=verdict,
        components=MappingProxyType({}),
        weaknesses=weaknesses,
        strengths=strengths,
    )
    return replace(FOUND, verdict=found)


def test_the_report_gives_the_verdict_why_and_every_control_in_both_languages() -> None:
    spanish = str(FOUND.report())
    english = str(FOUND.report("en"))

    verdict = FOUND.verdict.verdict
    assert spanish.startswith("# Robustez de una estrategia sobre TEST.MC")
    assert english.startswith("# Robustness of a strategy on TEST.MC")
    word = {"robust": "ROBUSTA", "fragile": "FRÁGIL", "overfit": "SOBREAJUSTADA"}[verdict]
    assert f"**Veredicto: {word}** ({FOUND.verdict.score}/100)" in spanish
    assert f"**Verdict: {verdict.upper()}**" in english
    for heading in ("## Lo que encontró cada control", "## Controles", "## Metodología"):
        assert heading in spanish
    assert "sin búsqueda: comparado con 7 vecinos" in spanish
    assert "la estrategia y 7 vecinos" in spanish
    assert "| Permutación (p-valor) |" in spanish
    assert "No es una recomendación de inversión." in spanish
    assert "It is not investment advice." in english


def test_the_method_names_the_policy_that_judged_and_the_notes_that_explain() -> None:
    calibrated = str(replace(FOUND, verdict=replace(FOUND.verdict, policy=CALIBRATED)).report())
    theirs = str(replace(FOUND, verdict=replace(FOUND.verdict, policy=CRYPTOWORLD)).report("en"))

    assert f"robusta desde {CALIBRATED.robust_from}" in calibrated
    assert "calibrados en mundos sintéticos" in calibrated
    assert "CryptoWorld's weights and thresholds: robust from 70, fragile from 45" in theirs
    assert " | 30% |" in theirs  # the PBO weighed as CryptoWorld weighs it
    assert set(METHOD_NOTES) <= set(METHODOLOGY)
    assert all(f"`{key}`" in calibrated for key in METHOD_NOTES)
    assert "docs/guide/methodology.md" in calibrated


def test_the_permutation_says_where_the_strategy_ranks_in_its_null() -> None:
    beaten_once = PermutationTest(
        observed=1.0, permuted=(0.5,) * 249 + (1.5,), untraded=0, p_value=2 / 251
    )
    beaten_by_none = replace(beaten_once, permuted=(0.5,) * 250, p_value=1 / 251)

    once = str(replace(FOUND, permutation=beaten_once).report())
    never = str(replace(FOUND, permutation=beaten_by_none).report("en"))

    assert "| 0,008 (percentil 99 de 250 permutaciones) |" in once  # 0.996, never 100
    assert "| 0.004 (percentile 100 of 250 permutations) |" in never


def test_each_finding_is_phrased_with_its_figure() -> None:
    every = tuple(Finding)

    text = str(_with(Verdict.OVERFIT, weaknesses=every).report())

    assert "en 0 de 40 velas comprobadas" in text  # the look-ahead, with what was checked
    assert "la probabilidad de sobreajuste (PBO) es alta" in text
    assert "RSI(14) depende de dónde empieza el histórico" in text
    assert "p = " in text
    assert "probabilidad de beneficio" in text


def test_each_verdict_explains_itself_with_what_decided_it() -> None:
    robust = str(_with(Verdict.ROBUST, strengths=(Finding.SIGNIFICANT, Finding.LOW_PBO)).report())
    fragile = str(_with(Verdict.FRAGILE, weaknesses=(Finding.LOW_DSR,)).report("en"))
    overfit = str(_with(Verdict.OVERFIT, weaknesses=(Finding.HIGH_PBO,)).report())

    assert "destaca por una ventaja significativa en la permutación" in robust
    assert " y una probabilidad de sobreajuste baja" in robust
    assert "the main weakness: the deflated Sharpe ratio is low" in fragile
    assert "el problema principal: la probabilidad de sobreajuste (PBO) es alta" in overfit


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        (Verdict.ROBUST, "Supera los controles de robustez. Aun así"),
        (Verdict.FRAGILE, "Muestra señales mixtas. Conviene"),
        (Verdict.OVERFIT, "ningún control habla a su favor"),
    ],
)
def test_a_verdict_without_findings_still_explains_itself(verdict: Verdict, expected: str) -> None:
    text = str(_with(verdict).report())

    assert expected in text
    assert text.count("Ninguna.") == 2  # no weakness and no strength


def test_what_was_not_measured_is_a_dash() -> None:
    blind = replace(
        FOUND,
        overfitting=None,
        deflated=None,
        bootstrap=None,
        bias=replace(FOUND.bias, lookahead=Lookahead(checked=0, leaks=()), drift={}),
    )

    unstable = _with(Verdict.OVERFIT, weaknesses=(Finding.RECURSIVE_INSTABILITY,)).verdict
    blank = str(blind.report())
    nameless = str(replace(blind, verdict=unstable).report())

    assert "— depende de dónde empieza el histórico (deriva de —)" in nameless
    assert "| Probabilidad de sobreajuste (PBO) | — |" in blank
    assert "| Sharpe deflactado | — |" in blank
    assert "| Fuga de información futura | — |" in blank
    assert "| Deriva recursiva máxima | — |" in blank


def test_a_strategy_that_never_trades_has_no_sharpe_to_report() -> None:
    never = StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, 1.0),)),
        exit=Block((Threshold(RSI, Operator.GT, 99.0),)),
    )

    text = str(strategy_robustness(SERIES, never, budget=PRESETS["fast"]).report())

    assert "Sin Sharpe: la estrategia no operó." in text


def test_a_searchs_trials_are_said_to_measure_selection() -> None:
    trials = [backtest_strategy(SERIES, spec) for spec in CLASSICS.values()]
    found = strategy_robustness(
        SERIES, CLASSICS["rsi_reversal"], budget=PRESETS["fast"], trials=trials, tried=300
    )

    text = str(found.report())

    assert found.trials is TrialSource.SEARCH
    assert "elegido entre 300 configuraciones" in text
    assert f"las {len(CLASSICS)} configuraciones de la búsqueda que la eligió" in text
