"""The whole Laboratory on worlds without edge, preset by preset (ADR-0060, ADR-0056).

The plan's criterion to close G4: fewer than 5 % of the Laboratory's runs on worlds without
edge may end with a strategy called robust, in every preset. CryptoWorld's own experiment of
6 August found 23 % to 90 %, depending on the preset.

Nightly only (``-m laboratory``, ``just laboratory-null-worlds <preset>``), one preset per job:
a run of ``balanced`` takes minutes and one of ``thorough`` far longer, so neither fits with the
other null worlds. The worlds are SYNTHETIC, built from the recorded Binance daily cassette
``binance/btc_usdt_1d_2025`` (real returns, for the texture): random walks with its volatility,
stationary bootstraps and block permutations of its demeaned returns, in turn. The runs go in
parallel, one per core; each world has its own seed, so the result does not depend on how
many cores there are.

It fails when the rate is above 5 % beyond doubt (its whole Wilson interval is), and writes what
it measured to ``$LABORATORY_NULL_WORLDS_REPORT`` when that is set, for the nightly job to
publish. ``$LABORATORY_NULL_WORLDS`` changes the number of worlds of every preset.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from investinglab.analytics.validation import NullWorld
from investinglab.domain import (
    FALSE_POSITIVE_LIMIT,
    LABORATORY_PRESETS,
    LaboratoryFalsePositives,
    LaboratoryRun,
)
from support.worlds import laboratory_run

pytestmark = [pytest.mark.slow, pytest.mark.laboratory]

SEED = 20261212
KINDS = tuple(NullWorld)
WORLDS = {"fast": 75, "balanced": 30, "thorough": 12}
"""Runs per preset, what a nightly job affords: 75 clean runs put the whole interval below 5 %."""
MEASURED: list[LaboratoryFalsePositives] = []


def _worlds(preset: str) -> int:
    found = os.environ.get("LABORATORY_NULL_WORLDS")
    return int(found) if found else WORLDS[preset]


def _bounds(low: float, high: float) -> str:
    return f"{low:.1%} a {high:.1%}"


def _report(measured: list[LaboratoryFalsePositives]) -> str:
    lines = [
        (
            "| Preset | Ejecuciones | Pruebas por ejecución | Con alguna robusta | Tasa | IC 95 % "
            "| Con alguna validada | IC 95 % |"
        ),
        "| :--- | ---: | ---: | ---: | ---: | :--- | ---: | :--- |",
    ]
    for found in measured:
        interval = found.interval()
        validated = found.validated_interval()
        bounds = "-" if interval is None else _bounds(interval.low, interval.high)
        kept = "-" if validated is None else _bounds(validated.low, validated.high)
        runs = len(found.runs)
        tried = sum(run.tried for run in found.runs) / runs
        lines.append(
            f"| {found.preset} | {runs} | {tried:.0f} | {found.flagged} | {found.rate:.1%} | "
            f"{bounds} | {found.validated} | {kept} |"
        )
    return "\n".join(lines) + "\n"


def _measure(preset: str) -> LaboratoryFalsePositives:
    worlds = _worlds(preset)
    with ProcessPoolExecutor(max_workers=min(os.cpu_count() or 1, worlds)) as pool:
        runs: list[LaboratoryRun] = list(
            pool.map(
                laboratory_run,
                [preset] * worlds,
                [KINDS[index % len(KINDS)] for index in range(worlds)],
                [(SEED, index) for index in range(worlds)],
            )
        )
    return LaboratoryFalsePositives.of(preset, runs)


@pytest.mark.parametrize("preset", list(LABORATORY_PRESETS))
def test_the_laboratory_approves_little_where_there_is_nothing(preset: str) -> None:
    found = _measure(preset)
    MEASURED.append(found)
    report = os.environ.get("LABORATORY_NULL_WORLDS_REPORT")
    if report:
        Path(report).write_text(_report(MEASURED), encoding="utf-8")

    assert len(found.runs) == _worlds(preset)
    assert not found.exceeds(FALSE_POSITIVE_LIMIT), _report([found])
