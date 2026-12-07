"""The runs of the Laboratory on SYNTHETIC null worlds, as recorded (ADR-0061).

``fixtures/synthetic/laboratory_null_worlds.csv`` is written by ``just record-laboratory``
(``scripts/laboratory_null_worlds.py record``): one row per run of the whole Laboratory on a
null world, with what it tried and what its gate approved, and the fingerprint of the
settings it ran with. It is not edited by hand.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Final

from investinglab.analytics.validation import NullWorld
from investinglab.domain.laboratory_null import NullRun

LABORATORY_SET: Final = (
    Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "laboratory_null_worlds.csv"
)


def row_run(row: dict[str, str]) -> NullRun:
    """One row of the set, as a run."""
    return NullRun(
        world=NullWorld(row["world"]),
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
        best_p=float(row["best_p"]) if row["best_p"] else None,
    )


def load_rows(path: Path = LABORATORY_SET) -> list[dict[str, str]]:
    """The rows of the set, as written."""
    with path.open(encoding="utf-8", newline="") as lines:
        return list(csv.DictReader(lines))


def load_runs(path: Path = LABORATORY_SET) -> list[NullRun]:
    """Every run of the set."""
    return [row_run(row) for row in load_rows(path)]
