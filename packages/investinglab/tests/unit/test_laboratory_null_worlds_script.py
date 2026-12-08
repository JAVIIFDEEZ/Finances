"""The script behind ``just record-laboratory`` and ``just laboratory-null-worlds`` (ADR-0061).

Recording takes hours, so here it records stand-in runs; what it does with them (resume,
order, CSV, the fingerprint) is what is tested. One run of the real thing is in the nightly
job, which checks it gives the row recorded.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from investinglab.domain.laboratory import LABORATORY_PRESETS
from investinglab.domain.laboratory_null import (
    LaboratoryRate,
    LaboratoryRun,
    LaboratoryWorld,
    laboratory_fingerprint,
)
from support.laboratory import row_run

if TYPE_CHECKING:
    from types import ModuleType

    import pytest

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"scripts_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = _load("laboratory_null_worlds")


def _stand_in(preset: str, world: LaboratoryWorld, index: int) -> dict[str, str]:
    """A run as recorded: ``fast`` robust in every third world, validated in odd ones."""
    robust = int(preset == "fast" and index % 3 == 0)
    validated = robust * (index % 2)
    run = LaboratoryRun(
        world=world,
        index=index,
        bars=1188,
        preset=preset,
        tried=400 + index,
        refused=1,
        rounds=1,
        gated=6,
        robust=robust,
        validated=validated,
        best_score=80 if robust else 30,
        best_p=0.02 if robust else 0.3,
        holdout_p=(0.005 if validated else 0.4) if robust else None,
    )
    row: dict[str, str] = script.run_row(run, laboratory_fingerprint())
    return row


def _written(folder: Path, rows: list[dict[str, str]]) -> Path:
    source = folder / "laboratory.csv"
    with source.open("w", encoding="utf-8", newline="") as lines:
        writer = csv.DictWriter(lines, fieldnames=script.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return source


def test_the_plan_runs_every_preset_on_the_same_worlds_the_costliest_first() -> None:
    found = script.plan()

    each = 2 * script.RUNS + script.EDGE_RUNS
    assert len(found) == len(LABORATORY_PRESETS) * each
    assert found[0][0] == "thorough"
    assert found[-1] == ("fast", LaboratoryWorld.MOMENTUM, script.EDGE_RUNS - 1)
    worlds = {preset: {(w, i) for p, w, i in found if p == preset} for preset in LABORATORY_PRESETS}
    assert worlds["fast"] == worlds["balanced"] == worlds["thorough"]
    null = [w for w, _ in worlds["fast"] if not w.edge]
    # 150 runs show 5 % beyond doubt with up to two validated, not only with none.
    assert len(null) == 150
    assert LaboratoryRate("fast", None, 1188, len(null), 2, 2).within()
    assert not LaboratoryRate("fast", None, 1188, len(null), 3, 3).within()


def test_recording_resumes_and_writes_the_runs_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, LaboratoryWorld, int]] = []

    def record_run(preset: str, world: LaboratoryWorld, index: int) -> dict[str, str]:
        calls.append((preset, world, index))
        return _stand_in(preset, world, index)

    monkeypatch.setattr(script, "record_run", record_run)
    out = tmp_path / "laboratory.csv"
    partial = script.partial_path(out)
    stale = {**_stand_in("fast", LaboratoryWorld.BOOTSTRAP, 0), "fingerprint": "000000000000"}
    kept = _stand_in("fast", LaboratoryWorld.RANDOM_WALK, 0)
    partial.write_text(json.dumps(kept) + "\n" + json.dumps(stale) + "\n", encoding="utf-8")

    assert script.record(out, runs=2, edge_runs=1, jobs=1) == 0

    assert len(calls) == 3 * (2 * 2 + 1) - 1  # the run with these settings was kept
    assert ("fast", LaboratoryWorld.RANDOM_WALK, 0) not in calls
    assert ("fast", LaboratoryWorld.BOOTSTRAP, 0) in calls  # a run of other settings is not
    with out.open(encoding="utf-8", newline="") as lines:
        rows = list(csv.DictReader(lines))
    assert [(r["preset"], r["world"], r["index"]) for r in rows[:5]] == [
        ("fast", "random_walk", "0"),
        ("fast", "random_walk", "1"),
        ("fast", "bootstrap", "0"),
        ("fast", "bootstrap", "1"),
        ("fast", "momentum", "0"),
    ]
    assert len(rows) == 15
    assert {r["fingerprint"] for r in rows} == {laboratory_fingerprint()}
    assert tuple(rows[0]) == script.COLUMNS
    assert script.record(out, runs=2, edge_runs=1, jobs=1) == 0  # nothing left to record
    assert len(calls) == 14


def test_a_row_reads_back_as_the_run_it_was() -> None:
    row = _stand_in("fast", LaboratoryWorld.BOOTSTRAP, 3)
    empty = {**row, "best_score": "", "best_p": "", "holdout_p": ""}

    run = row_run(row)

    assert script.run_row(run, row["fingerprint"]) == row
    assert run.holdout_p == 0.005
    assert (row_run(empty).best_score, row_run(empty).best_p, row_run(empty).holdout_p) == (
        None,
        None,
        None,
    )


def test_publishing_writes_what_each_preset_validated(tmp_path: Path) -> None:
    source = _written(tmp_path, [_stand_in(p, w, i) for p, w, i in script.plan(6, 3)])
    target = tmp_path / "laboratory_measured.py"

    assert script.publish(source, target) == 0

    text = target.read_text(encoding="utf-8")
    assert f'FINGERPRINT: Final = "{laboratory_fingerprint()}"' in text
    assert "RUNS: Final = 45" in text
    assert 'LaboratoryRate("fast", None, 1188, 12, 4, 2),' in text
    assert 'LaboratoryRate("fast", LaboratoryWorld.MOMENTUM, 1188, 3, 1, 0),' in text
    assert 'LaboratoryRate("fast", LaboratoryWorld.BOOTSTRAP, 1188, 6, 2, 1),' in text
    assert 'LaboratoryRate("thorough", None, 1188, 12, 0, 0),' in text
    assert "Do not edit by hand." in text


def test_a_set_of_other_settings_is_not_published(tmp_path: Path) -> None:
    stale = {**_stand_in("fast", LaboratoryWorld.BOOTSTRAP, 0), "fingerprint": "000000000000"}
    source = _written(tmp_path, [stale])
    target = tmp_path / "laboratory_measured.py"

    assert script.publish(source, target) == 1
    assert not target.exists()


def test_the_command_line_records_and_publishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, object]] = []

    def record(out: Path, *, runs: int, edge_runs: int, jobs: int) -> int:
        seen.append(("record", (out, runs, edge_runs, jobs)))
        return 0

    def publish(source: Path, target: Path) -> int:
        seen.append(("publish", (source, target)))
        return 0

    monkeypatch.setattr(script, "record", record)
    monkeypatch.setattr(script, "publish", publish)

    arguments = ["record", "--runs", "2", "--edge-runs", "1", "--jobs", "3", "--out", str(tmp_path)]
    assert script.main(arguments) == 0
    assert script.main(["publish"]) == 0
    assert seen == [
        ("record", (tmp_path, 2, 1, 3)),
        ("publish", (script.OUTPUT, script.MEASURED)),
    ]
