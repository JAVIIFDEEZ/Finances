"""The runs of the Laboratory on SYNTHETIC worlds, as recorded (ADR-0061).

``fixtures/synthetic/laboratory_null_worlds.csv`` is written by ``just record-laboratory``
(``scripts/laboratory_null_worlds.py record``): one row per run of the whole Laboratory on a
world without edge or with momentum, with what it tried, what its gate called robust and what
the holdout validated, and the fingerprint of the settings it ran with. It is not edited by
hand.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Final

from investinglab.domain.laboratory_null import LaboratoryRun, LaboratoryWorld

LABORATORY_SET: Final = (
    Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "laboratory_null_worlds.csv"
)


def _number(text: str) -> float | None:
    return float(text) if text else None


def row_run(row: dict[str, str]) -> LaboratoryRun:
    """One row of the set, as a run."""
    return LaboratoryRun(
        world=LaboratoryWorld(row["world"]),
        index=int(row["index"]),
        bars=int(row["bars"]),
        preset=row["preset"],
        tried=int(row["tried"]),
        refused=int(row["refused"]),
        rounds=int(row["rounds"]),
        gated=int(row["gated"]),
        robust=int(row["robust"]),
        validated=int(row["validated"]),
        best_score=int(row["best_score"]) if row["best_score"] else None,
        best_p=_number(row["best_p"]),
        holdout_p=_number(row["holdout_p"]),
    )


def load_rows(path: Path = LABORATORY_SET) -> list[dict[str, str]]:
    """The rows of the set, as written."""
    with path.open(encoding="utf-8", newline="") as lines:
        return list(csv.DictReader(lines))


def load_runs(path: Path = LABORATORY_SET) -> list[LaboratoryRun]:
    """Every run of the set."""
    return [row_run(row) for row in load_rows(path)]
