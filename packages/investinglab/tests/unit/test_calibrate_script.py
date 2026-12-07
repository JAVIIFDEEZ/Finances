"""The script behind ``just record-calibration`` and ``just calibration`` (ADR-0058).

Recording takes hours, so here it records stand-in rows; what it does with them (resume,
truths, order, CSV) is what is tested. The worlds themselves are built for real: SYNTHETIC,
from the recorded Binance daily cassette.
"""

from __future__ import annotations

import csv
import gzip
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import (
    CALIBRATED,
    CRYPTOWORLD,
    Diagnostics,
    NullWorld,
    VerdictPolicy,
)
from investinglab.analytics.validation.calibration import (
    FALSE_POSITIVE_LIMIT,
    CalibratedPolicy,
    Rate,
    null_tests_needed,
)
from investinglab.domain import PRESETS, Procedure, strategy_robustness
from investinglab.domain.calibration import CalibrationCase, calibrate_verdict
from investinglab.domain.calibration_measured import APPROVALS
from support.calibration import load_cases
from support.factories import gbm_prices, make_series

if TYPE_CHECKING:
    from types import ModuleType

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
SOURCE = Path(__file__).resolve().parents[2] / "src" / "investinglab"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"scripts_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = _load("calibrate_verdict")


def test_the_plans_record_940_worlds_and_the_long_ones_with_one_budget() -> None:
    found = script.plans()

    assert sum(plan.worlds for plan in found) == 940
    assert len({plan.key for plan in found}) == len(found)
    assert all(plan.presets == ("balanced",) for plan in found if plan.long)
    assert {plan.world for plan in found} == {*NullWorld, script.MEMORY}
    assert all(plan.worlds == 1 for plan in script.plans(0.001))


def test_every_group_has_null_tests_enough_to_show_five_percent_in_each_half() -> None:
    worlds: dict[tuple[str, bool], list[int]] = {}
    for plan in script.plans():
        if plan.world != script.MEMORY:
            for preset in plan.presets:
                halves = worlds.setdefault((preset, plan.long), [0, 0])
                for index in range(plan.worlds):  # even worlds choose, odd ones check
                    halves[index % 2] += 1

    # A search's best is one test per world, the fewest a group of the calibration has. At
    # 73 it would have to approve none; twice that leaves room for a false positive or two.
    assert len(worlds) == 4
    assert min(min(halves) for halves in worlds.values()) >= 2 * null_tests_needed()


@pytest.mark.parametrize(
    "plan",
    [
        script.Plan(script.MEMORY, 1, 0.7),
        script.Plan(NullWorld.RANDOM_WALK, 1, long=True),
        script.Plan(NullWorld.BOOTSTRAP, 1, long=True),
        script.Plan(NullWorld.BLOCK_PERMUTATION, 1),
    ],
    ids=lambda plan: plan.key,
)
def test_each_world_is_synthetic_and_the_same_every_time(plan: object) -> None:
    series = script._series()

    first, again = script._world(series, plan, 3), script._world(series, plan, 3)
    other = script._world(series, plan, 4)

    assert first.source.provider == "synthetic"
    assert np.array_equal(first.prices.to_numpy(), again.prices.to_numpy())
    assert not np.array_equal(first.prices.to_numpy(), other.prices.to_numpy())
    long = getattr(plan, "long", False)
    assert len(first.bars) == len(series.bars) * (script.LONG if long else 1)


def test_a_row_holds_what_each_control_measured() -> None:
    series = make_series(gbm_prices(300, sigma=0.3, seed=4), ohlc=True)
    test = strategy_robustness(series, CLASSICS["rsi_reversal"], budget=PRESETS["fast"])
    where = script._Where(script.Plan(script.MEMORY, 1, -1.0), 2, 300, "fast", Procedure.EACH)

    row = script._row(where, "rsi_reversal", test)

    assert list(row) == list(script.COLUMNS)
    assert row["persistence"] == "-1"
    assert row["procedure"] == "each"
    assert row["true_sharpe"] == ""  # filled once the truths are measured
    assert row["trades"] == str(len(test.backtest.trades))
    assert row["pbo"] == script._number(test.diagnostics.pbo)
    assert script._number(float("nan")) == ""
    assert script._number(0.123456789) == "0.123457"
    assert (script._flag(None), script._flag(True), script._flag(False)) == ("", "1", "0")


def _stand_in(plan: object, index: int) -> list[dict[str, str]]:
    row = dict.fromkeys(script.COLUMNS, "")
    row |= {
        "world": plan.world,  # type: ignore[attr-defined]
        "persistence": f"{plan.persistence:g}",  # type: ignore[attr-defined]
        "bars": "396",
        "index": str(index),
        "preset": "fast",
        "procedure": "each",
        "strategy": "sma_crossover",
    }
    return [row]


def load_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def test_recording_resumes_where_it_stopped_and_writes_the_truths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "set.csv.gz"
    plans = script.plans(0.001)
    first = plans[0]
    assert script.partial_path(out) == tmp_path / "set.jsonl"
    script.partial_path(out).write_text(
        json.dumps({"plan": first.key, "index": 0, "rows": _stand_in(first, 0)}) + "\n",
        encoding="utf-8",
    )
    recorded: list[tuple[str, int]] = []

    def record_world(plan: object, index: int) -> list[dict[str, str]]:
        recorded.append((plan.key, index))  # type: ignore[attr-defined]
        return _stand_in(plan, index)

    monkeypatch.setattr(script, "record_world", record_world)
    monkeypatch.setattr(
        script,
        "true_sharpes",
        lambda persistences: {f"{p:g}": {"sma_crossover": p} for p in persistences},
    )

    assert script.record(out, scale=0.001, jobs=1) == 0

    assert (first.key, 0) not in recorded
    assert len(recorded) == len(plans) - 1
    packed = out.read_bytes()
    assert packed[:2] == b"\x1f\x8b"  # gzipped
    assert packed[3:8] == b"\x00\x00\x00\x00\x00"  # no name and no time: the same bytes
    rows = load_rows(out)
    assert len(rows) == len(plans)
    assert [case.strategy for case in load_cases(out)] == [row["strategy"] for row in rows]
    memory = [row for row in rows if row["world"] == script.MEMORY]
    assert all(row["true_sharpe"] == row["persistence"] for row in memory)
    assert all(row["true_sharpe"] == "" for row in rows if row["world"] != script.MEMORY)
    keys = [(row["world"], float(row["persistence"])) for row in rows]
    assert keys == sorted(keys)


def test_the_policy_is_written_as_the_code_writes_it() -> None:
    literal = script.policy_literal(CRYPTOWORLD)

    assert literal.startswith("CALIBRATED: Final = VerdictPolicy(\n")
    assert "            Component.PBO: 0.3,\n" in literal
    assert "    robust_from=70,\n" in literal


def _case(index: int, *, true_sharpe: float | None, dsr: float, p_value: float) -> CalibrationCase:
    return CalibrationCase(
        world=script.MEMORY if true_sharpe is not None else "random_walk",
        persistence=0.0 if true_sharpe is None else 0.7,
        bars=396,
        index=index,
        preset="fast",
        procedure=Procedure.EACH,
        strategy="sma_crossover",
        true_sharpe=true_sharpe,
        diagnostics=Diagnostics(pbo=0.2, dsr=dsr, p_value=p_value),
    )


CASES = [  # both policies tell them apart: no edge fails every control, an edge passes them
    *(_case(i, true_sharpe=None, dsr=0.1, p_value=0.5) for i in range(4)),
    *(_case(i, true_sharpe=2.0, dsr=0.99, p_value=0.01) for i in range(4)),
]


def test_publishing_writes_what_both_policies_approve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "measured.py"
    chosen = CalibratedPolicy(CALIBRATED, Rate(2, 2), (Rate(2, 0),))
    monkeypatch.setattr(script, "_load", lambda source: CASES)
    monkeypatch.setattr(script, "calibrate_verdict", lambda cases: chosen)

    assert script.main(["publish", "--set", str(tmp_path / "set.csv"), "--out", str(target)]) == 0

    text = target.read_text(encoding="utf-8")
    assert "SET_WORLDS: Final = 8" in text
    assert "SET_TESTS: Final = 8" in text
    assert 'WorldTruth(0.7, "sma_crossover", 2.0),' in text
    assert 'Approval("calibrated", "fast", Procedure.EACH, 396, None, None, 2, 0),' in text
    assert 'Approval("calibrated", "fast", Procedure.EACH, 396, 2.0, 3.0, 2, 2),' in text
    assert 'Approval("cryptoworld", "fast", Procedure.EACH, 396, 2.0, 3.0, 2, 2),' in text
    namespace: dict[str, object] = {}
    exec(compile(text, str(target), "exec"), namespace)  # noqa: S102 - the generated module
    assert len(namespace["APPROVALS"]) == 4  # type: ignore[arg-type]


def test_publishing_refuses_a_policy_the_code_does_not_have(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "measured.py"
    other = VerdictPolicy(
        name="calibrated",
        weights=CRYPTOWORLD.weights,
        robust_from=CALIBRATED.robust_from + 1,
        fragile_from=CALIBRATED.fragile_from,
        cap_not_robust=CALIBRATED.robust_from,
        cap_overfit=CALIBRATED.cap_overfit,
    )
    chosen = CalibratedPolicy(other, Rate(2, 2), (Rate(2, 0),))
    monkeypatch.setattr(script, "_load", lambda source: CASES)
    monkeypatch.setattr(script, "calibrate_verdict", lambda cases: chosen)

    assert script.publish(tmp_path / "set.csv", target) == 1
    assert not target.exists()


# ── What is published: up to date with the recorded set ───────────────────


@pytest.fixture(scope="module")
def recorded() -> list[CalibrationCase]:
    return load_cases()


def test_the_calibrated_policy_is_what_the_recorded_set_chooses(
    recorded: list[CalibrationCase],
) -> None:
    chosen = calibrate_verdict(recorded)

    assert chosen.policy == CALIBRATED, "run `uv run just calibration` and write its policy"
    verdict = (SOURCE / "analytics" / "validation" / "verdict.py").read_text(encoding="utf-8")
    assert script.policy_literal(CALIBRATED) in verdict


def test_what_it_approves_is_published_as_measured(recorded: list[CalibrationCase]) -> None:
    published = (SOURCE / "domain" / "calibration_measured.py").read_text(encoding="utf-8")

    assert script.measured_module(recorded) == published, "run `uv run just calibration`"


def test_it_keeps_false_positives_in_check_where_it_was_not_chosen() -> None:
    nulls = [a for a in APPROVALS if a.policy == CALIBRATED.name and a.null]

    assert nulls
    for approval in nulls:
        interval = approval.interval()
        assert interval is not None
        assert interval.low <= FALSE_POSITIVE_LIMIT, approval
