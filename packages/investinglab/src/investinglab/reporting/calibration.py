"""The calibration of the robustness verdict, as a page of the documentation (ADR-0058).

``just calibration`` writes ``docs/guide/calibration.md`` from what the calibration measured
(:mod:`investinglab.domain.calibration_measured`): the policy and CryptoWorld's, how often each
calls *robust* where there is nothing to find, how often where there is, and how much data an
edge needs to be found. A test checks the page is up to date.
"""

from __future__ import annotations

import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Final

from investinglab.analytics.validation import CALIBRATED, CRYPTOWORLD, Component
from investinglab.analytics.validation.calibration import (
    DEFAULT_STEP,
    FALSE_POSITIVE_LIMIT,
    weight_grid,
)
from investinglab.domain.calibration import EDGE_WORTH_FINDING
from investinglab.domain.calibration_measured import (
    APPROVALS,
    SET_TESTS,
    SET_WORLDS,
    TRUE_SHARPES,
)
from investinglab.reporting.i18n import MISSING, Language, Translator
from investinglab.reporting.markdown import Align, MarkdownBuilder

if TYPE_CHECKING:
    from collections.abc import Sequence

    from investinglab.analytics.validation import VerdictPolicy
    from investinglab.domain.calibration import Approval
    from investinglab.reporting.markdown import MarkdownReport

__all__ = ["main", "render_calibration"]

type Bilingual = tuple[str, str]

_TEXT: Final[dict[str, Bilingual]] = {
    "title": ("Calibración del veredicto de robustez", "Calibration of the robustness verdict"),
    "intro": (
        (
            "El veredicto pesa cinco controles en una puntuación de 0 a 100 y dice «robusta», "
            "«frágil» o «sobreajustada» según dónde caiga "
            "([ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)). Sus pesos y sus "
            "umbrales no son una opinión: se eligen sobre {tests} pruebas de robustez en {worlds} "
            "mundos SINTÉTICOS cuya verdad se conoce, y se miden sobre la mitad de los mundos con "
            "la que no se eligieron ([ADR-0058](../adr/0058-calibrated-verdict.md)). Esta página "
            "la genera `just calibration`; no se edita a mano."
        ),
        (
            "The verdict weighs five controls into a score from 0 to 100 and says *robust*, "
            "*fragile* or *overfit* depending on where it lands "
            "([ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)). Its weights and "
            "thresholds are not an opinion: they are chosen on {tests} robustness tests in "
            "{worlds} SYNTHETIC worlds whose truth is known, and measured on the half of the "
            "worlds they were not chosen on ([ADR-0058](../adr/0058-calibrated-verdict.md)). `just "
            "calibration` generates this page; it is not edited by hand."
        ),
    ),
    "how": ("Cómo se elige", "How it is chosen"),
    "how.text": (
        (
            "* **Mundos nulos** (paseo aleatorio, *bootstrap* estacionario y permutación de "
            "bloques de los retornos sin media de BTC/USDT diario): no hay nada que encontrar, así "
            "que toda «robusta» es un falso positivo.\n* **Mundos con memoria**: el mismo "
            "*bootstrap* más una deriva que sigue a la media de los últimos 20 retornos (inercia) "
            "o va contra ella (reversión). El Sharpe verdadero de cada estrategia en cada mundo se "
            "mide en caminos largos del mismo mundo; desde {edge} es una ventaja que merece "
            "encontrarse.\n* **«Robusta» es una prueba al {limit}.** Entre las {weightings} "
            "ponderaciones de los cinco controles en pasos de {step}, y para cada una el umbral "
            "más bajo cuya tasa de falsos positivos no pasa del {limit} sin duda (el extremo alto "
            "de su intervalo de Wilson) en cada presupuesto, procedimiento y longitud, gana la que "
            "aprueba más ventajas.\n* **«Frágil» pesa igual los dos errores:** empieza donde la "
            "parte de ventajas que pasa menos la de pruebas nulas que pasa es máxima (la J de "
            "Youden).\n* **Las salvaguardas siguen siendo reglas:** un PBO por encima de {pbo_low} "
            "la deja por debajo de «robusta», por encima de {pbo_high} por debajo de «frágil», y "
            "una fuga de información futura la hace «sobreajustada»."
        ),
        (
            "* **Null worlds** (random walk, stationary bootstrap and block permutation of the "
            "demeaned returns of daily BTC/USDT): there is nothing to find, so every *robust* is a "
            "false positive.\n* **Worlds with memory**: the same bootstrap plus a drift that "
            "follows the mean of the last 20 returns (momentum) or opposes it (reversion). Each "
            "strategy's true Sharpe ratio in each world is measured on long paths of the same "
            "world; from {edge} it is an edge worth finding.\n* ***Robust* is a test at {limit}.** "
            "Among the {weightings} weightings of the five controls in steps of {step}, and for "
            "each the lowest threshold whose false positive rate stays at {limit} or below beyond "
            "doubt (the top of its Wilson interval) in every budget, procedure and length, the one "
            "that approves the most edges wins.\n* ***Fragile* weighs both errors alike:** it "
            "starts where the share of edges that pass minus the share of null tests that pass is "
            "largest (Youden's J).\n* **The guardrails stay rules:** a PBO above {pbo_low} keeps "
            "it below *robust*, above {pbo_high} below *fragile*, and a look-ahead makes it "
            "*overfit*."
        ),
    ),
    "policy": ("La política", "The policy"),
    "col.control": ("Control", "Control"),
    "col.calibrated": ("Calibrada", "Calibrated"),
    "col.cryptoworld": ("CryptoWorld", "CryptoWorld"),
    "row.robust": ("Robusta desde", "Robust from"),
    "row.fragile": ("Frágil desde", "Fragile from"),
    "policy.unweighted": (
        (
            "Un control con peso 0 no cuenta en la puntuación, pero se sigue midiendo: el informe "
            "lo enseña como debilidad o fortaleza, y las salvaguardas del PBO y de la fuga de "
            "información futura se aplican igual."
        ),
        (
            "A control weighing 0 does not count in the score, but it is still measured: the "
            "report shows it as a weakness or a strength, and the guardrails of the PBO and the "
            "look-ahead apply all the same."
        ),
    ),
    "false_positives": (
        "Falsos positivos: lo que aprueba sin ventaja",
        "False positives: what it approves without edge",
    ),
    "false_positives.text": (
        (
            "Pruebas en mundos nulos de {bars} velas (la mitad de comprobación). El límite es el "
            "{limit}: lo cumple si el extremo alto del intervalo no lo pasa."
        ),
        (
            "Tests in null worlds of {bars} bars (the check half). The limit is {limit}: it is met "
            "when the top of the interval does not pass it."
        ),
    ),
    "power": (
        "Potencia: lo que aprueba cuando hay ventaja",
        "Power: what it approves when there is an edge",
    ),
    "power.text": (
        (
            "Pruebas en mundos con memoria de {bars} velas, por el Sharpe verdadero de la "
            "estrategia probada. Las que pierden (Sharpe verdadero por debajo de 0) son también "
            "falsos positivos si se aprueban."
        ),
        (
            "Tests in worlds with memory of {bars} bars, by the true Sharpe ratio of the strategy "
            "tested. Those that lose (a true Sharpe ratio below 0) are false positives too if "
            "approved."
        ),
    ),
    "needed": ("Cuántos datos hacen falta", "How much data it takes"),
    "needed.text": (
        (
            "Con un año de velas diarias, el error de un Sharpe anualizado es de alrededor de 1: "
            "una ventaja modesta no se distingue de la suerte, la valide quien la valide. Con el "
            "presupuesto `balanced`, la misma ventaja con un año y con tres:"
        ),
        (
            "With a year of daily bars, the error of an annualised Sharpe ratio is about 1: a "
            "modest edge cannot be told from luck, whoever validates it. With the `balanced` "
            "budget, the same edge with one year and with three:"
        ),
    ),
    "truth": ("Los mundos con memoria", "The worlds with memory"),
    "truth.text": (
        (
            "El Sharpe verdadero de cada estrategia clásica en cada mundo con memoria, medido en "
            "16 caminos de 4.000 velas."
        ),
        (
            "The true Sharpe ratio of each classic strategy in each world with memory, measured on "
            "16 paths of 4,000 bars."
        ),
    ),
    "col.preset": ("Presupuesto", "Budget"),
    "col.procedure": ("Procedimiento", "Procedure"),
    "col.tests": ("Pruebas", "Tests"),
    "col.robust": ("Robustas", "Robust"),
    "col.rate": ("Tasa", "Rate"),
    "col.interval": ("IC 95 %", "95% CI"),
    "col.true": ("Sharpe verdadero", "True Sharpe"),
    "col.world": ("Mundo", "World"),
    "col.strategy": ("Estrategia", "Strategy"),
    "col.bars": ("Velas", "Bars"),
    "procedure.each": ("cada una", "each"),
    "procedure.best": ("la mejor", "the best"),
    "losing": ("por debajo de 0", "below 0"),
    "momentum": ("inercia φ = {p}", "momentum φ = {p}"),
    "reversion": ("reversión φ = {p}", "reversion φ = {p}"),
}

_CONTROLS: Final[dict[Component, Bilingual]] = {
    Component.PBO: ("PBO (1 - PBO)", "PBO (1 - PBO)"),
    Component.DSR: ("Sharpe deflactado", "Deflated Sharpe ratio"),
    Component.WALK_FORWARD: ("Walk-forward", "Walk-forward"),
    Component.BOOTSTRAP: ("Bootstrap de operaciones", "Trade bootstrap"),
    Component.PERMUTATION: ("Permutación", "Permutation"),
}
_PRESETS: Final = ("fast", "balanced", "thorough")


def _text(key: str, index: int, **params: object) -> str:
    return _TEXT[key][index].format(**params)


def _interval(item: Approval, tr: Translator) -> str:
    found = item.interval()
    if found is None:
        return MISSING
    return tr.text("common.interval", low=tr.percent(found.low), high=tr.percent(found.high))


def _band(item: Approval, tr: Translator, index: int) -> str:
    low, high = item.edge_from, item.edge_to
    if low is None or high is None:
        return MISSING
    if math.isinf(low):
        return _text("losing", index)
    if math.isinf(high):
        return f"≥ {tr.number(low, 1)}"
    return tr.text("common.interval", low=tr.number(low, 1), high=tr.number(high, 1))


def _rate(item: Approval | None, tr: Translator) -> str:
    if item is None:
        return MISSING
    return f"{tr.percent(item.rate)} ({item.approved}/{item.tested})"


def _by_key(items: Sequence[Approval]) -> dict[tuple[str, str, int, float | None], Approval]:
    return {(i.preset, str(i.procedure), i.bars, i.edge_from): i for i in items}


def _policy_table(doc: MarkdownBuilder, tr: Translator, index: int) -> None:
    policies: Sequence[VerdictPolicy] = (CALIBRATED, CRYPTOWORLD)
    rows: list[list[str]] = [
        [_CONTROLS[c][index], *(tr.percent(p.weights[c], 0) for p in policies)] for c in _CONTROLS
    ]
    rows.append([_text("row.robust", index), *(str(p.robust_from) for p in policies)])
    rows.append([_text("row.fragile", index), *(str(p.fragile_from) for p in policies)])
    doc.table(
        [
            _text("col.control", index),
            _text("col.calibrated", index),
            _text("col.cryptoworld", index),
        ],
        rows,
        align=[Align.LEFT, Align.RIGHT, Align.RIGHT],
    )


def _procedure(item: Approval, index: int) -> str:
    return _text(f"procedure.{item.procedure}", index)


def render_calibration(language: Language | str = Language.ES) -> MarkdownReport:
    """The calibration as Markdown (``just calibration`` publishes it)."""
    tr = Translator(language)
    index = 0 if tr.language is Language.ES else 1
    limit = tr.percent(FALSE_POSITIVE_LIMIT, 0)
    calibrated = [a for a in APPROVALS if a.policy == CALIBRATED.name]
    theirs = _by_key([a for a in APPROVALS if a.policy == CRYPTOWORLD.name])
    lengths = sorted({a.bars for a in calibrated})
    short = lengths[0]
    doc = MarkdownBuilder()
    doc.heading(_text("title", index), 1)
    doc.paragraph(_text("intro", index, tests=tr.integer(SET_TESTS), worlds=tr.integer(SET_WORLDS)))
    doc.heading(_text("how", index), 2)
    doc.paragraph(
        _text(
            "how.text",
            index,
            edge=tr.number(EDGE_WORTH_FINDING, 1),
            limit=limit,
            weightings=tr.integer(len(weight_grid(DEFAULT_STEP))),
            step=tr.number(DEFAULT_STEP, 2),
            pbo_low=tr.number(CALIBRATED.pbo_not_robust, 1),
            pbo_high=tr.number(CALIBRATED.pbo_overfit, 1),
        )
    )
    doc.heading(_text("policy", index), 2)
    _policy_table(doc, tr, index)
    if any(weight == 0 for weight in CALIBRATED.weights.values()):
        doc.paragraph(_text("policy.unweighted", index))
    headers = [
        _text("col.preset", index),
        _text("col.procedure", index),
        _text("col.tests", index),
        _text("col.calibrated", index),
        _text("col.interval", index),
        _text("col.cryptoworld", index),
    ]
    align = [Align.LEFT, Align.LEFT, Align.RIGHT, Align.RIGHT, Align.LEFT, Align.RIGHT]
    for bars in lengths:
        doc.heading(f"{_text('false_positives', index)} ({bars})", 2)
        doc.paragraph(_text("false_positives.text", index, bars=tr.integer(bars), limit=limit))
        rows = [
            [
                f"`{a.preset}`",
                _procedure(a, index),
                tr.integer(a.tested),
                _rate(a, tr),
                _interval(a, tr),
                _rate(theirs.get((a.preset, str(a.procedure), a.bars, None)), tr),
            ]
            for a in calibrated
            if a.null and a.bars == bars
        ]
        doc.table(headers, rows, align=align)
    for bars in lengths:
        doc.heading(f"{_text('power', index)} ({bars})", 2)
        doc.paragraph(_text("power.text", index, bars=tr.integer(bars)))
        rows = [
            [
                _band(a, tr, index),
                f"`{a.preset}`",
                _procedure(a, index),
                tr.integer(a.tested),
                _rate(a, tr),
                _rate(theirs.get((a.preset, str(a.procedure), a.bars, a.edge_from)), tr),
            ]
            for a in sorted(
                (a for a in calibrated if not a.null and a.bars == bars),
                key=lambda a: (a.edge_from or 0.0, _PRESETS.index(a.preset), str(a.procedure)),
            )
        ]
        doc.table(
            [_text("col.true", index), *headers[:4], _text("col.cryptoworld", index)],
            rows,
            align=[Align.LEFT, *align[:4], Align.RIGHT],
        )
    if len(lengths) > 1:
        doc.heading(_text("needed", index), 2)
        doc.paragraph(_text("needed.text", index))
        found: dict[tuple[float | None, str], dict[int, Approval]] = defaultdict(dict)
        for a in calibrated:
            if a.preset == "balanced" and not a.null:
                found[(a.edge_from, str(a.procedure))][a.bars] = a
        rows = [
            [
                _band(by_bars[short], tr, index),
                _procedure(by_bars[short], index),
                *(_rate(by_bars.get(bars), tr) for bars in lengths),
            ]
            for (_, _), by_bars in sorted(found.items(), key=lambda kv: (kv[0][0] or 0.0, kv[0][1]))
            if short in by_bars
        ]
        doc.table(
            [
                _text("col.true", index),
                _text("col.procedure", index),
                *(f"{_text('col.bars', index)}: {tr.integer(b)}" for b in lengths),
            ],
            rows,
            align=[Align.LEFT, Align.LEFT, *([Align.RIGHT] * len(lengths))],
        )
    doc.heading(_text("truth", index), 2)
    doc.paragraph(_text("truth.text", index))
    doc.table(
        [_text("col.world", index), _text("col.strategy", index), _text("col.true", index)],
        [
            [
                _text(
                    "momentum" if t.persistence > 0 else "reversion",
                    index,
                    p=tr.number(t.persistence, 1),
                ),
                f"`{t.strategy}`",
                tr.number(t.true_sharpe, 2),
            ]
            for t in TRUE_SHARPES
        ],
        align=[Align.LEFT, Align.LEFT, Align.RIGHT],
    )
    return doc.build()


def main(argv: list[str] | None = None) -> int:
    """Write the page in Spanish: ``python -m investinglab.reporting.calibration <file>``."""
    arguments = sys.argv[1:] if argv is None else argv
    render_calibration().save(Path(arguments[0] if arguments else "docs/guide/calibration.md"))
    return 0


if __name__ == "__main__":  # pragma: no cover - thin CLI wrapper
    raise SystemExit(main())
