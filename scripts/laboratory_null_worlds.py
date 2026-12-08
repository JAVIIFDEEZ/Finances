"""Record and publish what the Laboratory validates on SYNTHETIC worlds (ADR-0061).

The Laboratory searches hundreds of strategies, gates the best with the robustness verdict
and confirms the robust ones on the holdout. This script runs it whole, with each preset, on
SYNTHETIC worlds built from the recorded Binance daily cassette, three times its length
(:mod:`investinglab.domain.laboratory_null`): random walks and stationary bootstraps of its
demeaned returns, where nothing can be found, so a run that validates a strategy is a run
with a false positive; and worlds with strong momentum, where what it validates is what it
finds.

Recording takes hours (``--jobs`` processes in parallel) and resumes where it stopped: each
run done is appended to a ``.jsonl`` file next to the output (``laboratory_null_worlds.jsonl``,
ignored by git). The output is one row per run in
``tests/fixtures/synthetic/laboratory_null_worlds.csv``, with the fingerprint of the settings
it was recorded with (:func:`~investinglab.domain.laboratory_null.laboratory_fingerprint`).

Publishing is quick: it checks every row has the code's fingerprint and writes what each
preset validated to ``investinglab/domain/laboratory_measured.py``.

Usage::

    uv run python scripts/laboratory_null_worlds.py record   # just record-laboratory
    uv run python scripts/laboratory_null_worlds.py record --runs 2 --edge-runs 1 --out pilot.csv
    uv run python scripts/laboratory_null_worlds.py publish  # just laboratory-null-worlds
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import TYPE_CHECKING, Final

from investinglab.config import get_logger
from investinglab.domain.laboratory import LABORATORY_PRESETS
from investinglab.domain.laboratory_null import (
    LaboratoryRate,
    LaboratoryRun,
    LaboratoryWorld,
    laboratory_fingerprint,
    laboratory_rates,
    laboratory_run,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from investinglab.domain import PriceSeries

ROOT: Final = Path(__file__).resolve().parents[1]
TESTS: Final = ROOT / "packages" / "investinglab" / "tests"
OUTPUT: Final = TESTS / "fixtures" / "synthetic" / "laboratory_null_worlds.csv"
SOURCE: Final = ROOT / "packages" / "investinglab" / "src" / "investinglab"
MEASURED: Final = SOURCE / "domain" / "laboratory_measured.py"
RUNS: Final = 75
"""Worlds without edge of each kind per preset: 150 runs, enough to show 5 % beyond doubt with
two runs validated (with 73, only with none)."""
EDGE_RUNS: Final = 30
"""Worlds with momentum per preset: enough to tell what it finds from what it finds by luck."""
NULL_WORLDS: Final = tuple(world for world in LaboratoryWorld if not world.edge)
COLUMNS: Final = (
    "fingerprint",
    "preset",
    "world",
    "index",
    "bars",
    "tried",
    "refused",
    "rounds",
    "gated",
    "robust",
    "validated",
    "best_score",
    "best_p",
    "holdout_p",
)
_COSTLIEST_FIRST: Final = tuple(reversed(list(LABORATORY_PRESETS)))

logger = get_logger(__name__)


def _series() -> PriceSeries:
    sys.path.insert(0, str(TESTS))
    from support.worlds import bitcoin_daily  # noqa: PLC0415 - the tests' helpers

    return bitcoin_daily()


def _rows(source: Path) -> list[dict[str, str]]:
    sys.path.insert(0, str(TESTS))
    from support.laboratory import load_rows  # noqa: PLC0415 - the tests' helpers

    return load_rows(source)


def _run(row: dict[str, str]) -> LaboratoryRun:
    sys.path.insert(0, str(TESTS))
    from support.laboratory import row_run  # noqa: PLC0415 - the tests' helpers

    return row_run(row)


def record_run(preset: str, world: LaboratoryWorld, index: int) -> dict[str, str]:
    """One run of the Laboratory on a SYNTHETIC world, as a row of the set."""
    found = laboratory_run(_series(), world, index, preset)
    return run_row(found, laboratory_fingerprint())


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.6g}"


def run_row(run: LaboratoryRun, fingerprint: str) -> dict[str, str]:
    """A run as a row of the CSV."""
    return {
        "fingerprint": fingerprint,
        "preset": run.preset,
        "world": str(run.world),
        "index": str(run.index),
        "bars": str(run.bars),
        "tried": str(run.tried),
        "refused": str(run.refused),
        "rounds": str(run.rounds),
        "gated": str(run.gated),
        "robust": str(run.robust),
        "validated": str(run.validated),
        "best_score": "" if run.best_score is None else str(run.best_score),
        "best_p": _number(run.best_p),
        "holdout_p": _number(run.holdout_p),
    }


def partial_path(out: Path) -> Path:
    """The file each run is appended to as it is recorded: the set's name, ``.jsonl``."""
    return out.with_name(out.name.split(".", 1)[0] + ".jsonl")


def _key(preset: str, world: LaboratoryWorld | str, index: int) -> tuple[str, str, int]:
    return preset, str(world), index


def _done(partial: Path, fingerprint: str) -> dict[tuple[str, str, int], dict[str, str]]:
    """The runs already recorded with these settings (others are of other settings)."""
    if not partial.exists():
        return {}
    found: dict[tuple[str, str, int], dict[str, str]] = {}
    with partial.open(encoding="utf-8") as lines:
        for row in map(json.loads, lines):
            if row["fingerprint"] == fingerprint:
                found[_key(row["preset"], row["world"], int(row["index"]))] = row
    return found


def _recorded(
    pending: Sequence[tuple[str, LaboratoryWorld, int]], jobs: int
) -> Iterator[dict[str, str]]:
    """Each run as it is recorded: in this process with one job, else in a pool."""
    if jobs == 1:
        for job in pending:
            yield record_run(*job)
        return
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(record_run, *job) for job in pending]
        for future in as_completed(futures):
            yield future.result()


def plan(runs: int = RUNS, edge_runs: int = EDGE_RUNS) -> list[tuple[str, LaboratoryWorld, int]]:
    """Every run: each preset on each world, the costliest preset first.

    ``runs`` worlds of each kind without edge, then ``edge_runs`` with momentum.
    """
    return [
        job
        for preset in _COSTLIEST_FIRST
        for job in (
            *((preset, world, index) for index in range(runs) for world in NULL_WORLDS),
            *((preset, LaboratoryWorld.MOMENTUM, index) for index in range(edge_runs)),
        )
    ]


def _row_order(row: dict[str, str]) -> tuple[int, int, int]:
    """Presets in their order, then kinds of world, then worlds."""
    return (
        list(LABORATORY_PRESETS).index(row["preset"]),
        list(LaboratoryWorld).index(LaboratoryWorld(row["world"])),
        int(row["index"]),
    )


def record(out: Path, *, runs: int, edge_runs: int, jobs: int) -> int:
    """Record every run not yet in the partial file, then write the CSV."""
    fingerprint = laboratory_fingerprint()
    partial = partial_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    todo = plan(runs, edge_runs)
    done = _done(partial, fingerprint)
    pending = [job for job in todo if _key(*job) not in done]
    logger.info("laboratory.start", runs=len(todo), pending=len(pending), jobs=jobs)
    with partial.open("a", encoding="utf-8") as f:
        for finished, row in enumerate(_recorded(pending, jobs), start=1):
            f.write(json.dumps(row) + "\n")
            f.flush()
            done[_key(row["preset"], row["world"], int(row["index"]))] = row
            logger.info(
                "laboratory.run",
                preset=row["preset"],
                world=row["world"],
                index=row["index"],
                robust=row["robust"],
                validated=row["validated"],
                done=finished,
            )
    rows = [done[_key(*job)] for job in todo]
    rows.sort(key=_row_order)
    with out.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    logger.info("laboratory.written", rows=len(rows), path=str(out))
    return 0


def _group(item: LaboratoryRate) -> str:
    world = "None" if item.world is None else f"LaboratoryWorld.{item.world.name}"
    return (
        f"    LaboratoryRate({json.dumps(item.preset)}, {world}, {item.bars}, "
        f"{item.runs}, {item.robust}, {item.validated}),"
    )


def measured_module(runs: Sequence[LaboratoryRun], fingerprint: str) -> str:
    """The generated module with what each preset validated on each kind of world."""
    by_preset = laboratory_rates(runs)
    by_world = laboratory_rates(runs, by_world=True)
    lines = [
        '"""What the Laboratory validated on SYNTHETIC worlds (ADR-0061).',
        "",
        "Generated by ``just laboratory-null-worlds`` from the SYNTHETIC set",
        "(``tests/fixtures/synthetic/laboratory_null_worlds.csv``): with each preset, how many",
        "runs had a candidate robust in the search and how many a strategy validated, on worlds",
        "without edge (false positives) and with momentum (what it finds). Do not edit by hand.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "from typing import Final",
        "",
        "from investinglab.domain.laboratory_null import LaboratoryRate, LaboratoryWorld",
        "",
        '__all__ = ["BY_PRESET", "BY_WORLD", "FINGERPRINT", "RUNS"]',
        "",
        f"FINGERPRINT: Final = {json.dumps(fingerprint)}",
        '"""The settings it was measured with (``laboratory_fingerprint()``)."""',
        f"RUNS: Final = {len(runs)}",
        '"""Runs of the Laboratory, every preset."""',
        "",
        "BY_PRESET: Final = (",
        *[_group(item) for item in by_preset],
        ")",
        '"""Each preset, the worlds without edge together, then those with momentum."""',
        "",
        "BY_WORLD: Final = (",
        *[_group(item) for item in by_world],
        ")",
        '"""Each preset on each kind of world."""',
        "",
    ]
    return "\n".join(lines)


def publish(source: Path, target: Path) -> int:
    """Check the set is of these settings and write what each preset validated."""
    rows = _rows(source)
    fingerprint = laboratory_fingerprint()
    stale = sorted({row["fingerprint"] for row in rows} - {fingerprint})
    if stale or not rows:
        logger.error(
            "laboratory.stale_set",
            recorded=stale,
            code=fingerprint,
            remedy="just record-laboratory",
        )
        return 1
    runs = [_run(row) for row in rows]
    target.write_text(measured_module(runs, fingerprint), encoding="utf-8")
    for item in laboratory_rates(runs):
        interval = item.validations.interval()
        logger.info(
            "laboratory.preset",
            preset=item.preset,
            world=str(item.world) if item.edge else "without edge",
            runs=item.runs,
            robust=item.robust,
            validated=item.validated,
            low=None if interval is None else round(interval.low, 4),
            high=None if interval is None else round(interval.high, 4),
        )
    logger.info("laboratory.published", path=str(target), runs=len(runs))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments and record or publish."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    recording = commands.add_parser("record", help="record the runs (hours)")
    recording.add_argument("--out", type=Path, default=OUTPUT)
    recording.add_argument("--runs", type=int, default=RUNS, help="worlds of each kind")
    recording.add_argument("--edge-runs", type=int, default=EDGE_RUNS, help="worlds with momentum")
    recording.add_argument("--jobs", type=int, default=4)
    publishing = commands.add_parser("publish", help="publish what each preset validated")
    publishing.add_argument("--set", type=Path, default=OUTPUT, dest="source")
    publishing.add_argument("--out", type=Path, default=MEASURED)
    args = parser.parse_args(argv)
    if args.command == "record":
        return record(args.out, runs=args.runs, edge_runs=args.edge_runs, jobs=args.jobs)
    return publish(args.source, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
