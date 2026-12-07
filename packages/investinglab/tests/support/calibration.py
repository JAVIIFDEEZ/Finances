"""The calibration set of the robustness verdict, as recorded (ADR-0058).

``fixtures/synthetic/verdict_calibration.csv.gz`` is written by ``just record-calibration``
(``scripts/calibrate_verdict.py record``): one row per robustness test on a SYNTHETIC world,
with what each control measured and the true Sharpe ratio of the strategy there, as a
gzipped CSV. It is not edited by hand.
"""

from __future__ import annotations

import csv
import gzip
from pathlib import Path
from typing import Final

from investinglab.analytics.validation import Diagnostics, WalkForwardEfficiency
from investinglab.domain import Procedure
from investinglab.domain.calibration import CalibrationCase

CALIBRATION_SET: Final = (
    Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "verdict_calibration.csv.gz"
)


def _number(cell: str) -> float | None:
    return None if cell == "" else float(cell)


def _flag(cell: str) -> bool | None:
    return None if cell == "" else bool(int(cell))


def case(row: dict[str, str]) -> CalibrationCase:
    """One row of the set, as a case."""
    efficiency, sharpe = _number(row["walk_efficiency"]), _number(row["walk_sharpe"])
    walk = (
        () if efficiency is None or sharpe is None else (WalkForwardEfficiency(efficiency, sharpe),)
    )
    return CalibrationCase(
        world=row["world"],
        persistence=float(row["persistence"]),
        bars=int(row["bars"]),
        index=int(row["index"]),
        preset=row["preset"],
        procedure=Procedure(row["procedure"]),
        strategy=row["strategy"],
        true_sharpe=_number(row["true_sharpe"]),
        diagnostics=Diagnostics(
            pbo=_number(row["pbo"]),
            dsr=_number(row["dsr"]),
            walk_forward=walk,
            profit_share=_number(row["profit_share"]),
            p_value=_number(row["p_value"]),
            leaky=_flag(row["leaky"]),
            unstable=_flag(row["unstable"]),
        ),
    )


def load_cases(path: Path = CALIBRATION_SET) -> list[CalibrationCase]:
    """Every test of the recorded set."""
    with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
        return [case(row) for row in csv.DictReader(source)]
