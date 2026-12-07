"""Record and publish the calibration of the robustness verdict (ADR-0058).

The verdict weighs five controls into a score. Which weights, and from which score it says
*robust*, is decided on what this script records: thousands of robustness tests on SYNTHETIC
worlds whose edge is known by construction.

* **Null worlds** (ADR-0056): random walks, stationary bootstraps and block permutations of
  the demeaned returns of the recorded Binance daily cassette. Nothing to find in them.
* **Worlds with memory**: the same bootstrap plus a drift that follows (momentum) or opposes
  (reversion) the mean of the last 20 returns. Each strategy's true Sharpe ratio there is
  measured on long paths of the same world, so every test knows what it should have found.

Every world is tested with each budget (``fast``, ``balanced``, ``thorough``) and both
procedures (each strategy on its own, the best of them as a search would choose). The script
writes what each control measured, not a verdict: the calibration weighs it afterwards with
any policy. One row per test, in ``tests/fixtures/synthetic/verdict_calibration.csv.gz``: a
CSV, compressed so that it stays below the repository's 1 MB per file, and written so that the
same recording gives the same bytes.

Recording takes hours (``--jobs`` processes in parallel) and resumes where it stopped: each
world done is appended to a ``.jsonl`` file next to the output (``verdict_calibration.jsonl``,
ignored by git).

Publishing is quick: it chooses the policy on half of the worlds, checks that it is the
``CALIBRATED`` one in the code (or says what to write there), and writes what both policies,
the calibrated one and CryptoWorld's, approve on the other half to
``investinglab/domain/calibration_measured.py``.

Usage::

    uv run python scripts/calibrate_verdict.py record     # just record-calibration
    uv run python scripts/calibrate_verdict.py record --scale 0.1 --out /tmp/pilot.csv.gz
    uv run python scripts/calibrate_verdict.py publish    # just calibration
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import CALIBRATED, CRYPTOWORLD, NullWorld
from investinglab.config import get_logger
from investinglab.domain import (
    PRESETS,
    Procedure,
    edge_series,
    edge_sharpes,
    null_series,
    procedure_robustness,
)
from investinglab.domain.calibration import approvals, calibrate_verdict, truths

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from investinglab.analytics.validation import VerdictPolicy
    from investinglab.domain import PriceSeries, StrategyRobustness
    from investinglab.domain.calibration import Approval, CalibrationCase, WorldTruth

ROOT: Final = Path(__file__).resolve().parents[1]
TESTS: Final = ROOT / "packages" / "investinglab" / "tests"
OUTPUT: Final = TESTS / "fixtures" / "synthetic" / "verdict_calibration.csv.gz"
SOURCE: Final = ROOT / "packages" / "investinglab" / "src" / "investinglab"
MEASURED: Final = SOURCE / "domain" / "calibration_measured.py"
SEED: Final = 20261204
MEMORY: Final = "memory"
ALL_PRESETS: Final = ("fast", "balanced", "thorough")
LONG: Final = 3
"""How many times the cassette's length the long worlds are (about three years)."""
NULL_WORLDS: Final = 100
"""Null worlds of each kind and length one year: 150 in each half for a search's best."""
LONG_NULL_WORLDS: Final = 150
"""Long null worlds of each kind: two kinds, so 150 in each half for a search's best too.

A search's best is one test per world, and a group needs at least 73 null tests to show a
rate of 5 % beyond doubt (:func:`~investinglab.analytics.validation.calibration.null_tests_needed`).
"""
EDGE_WORLDS: Final = 40
"""Worlds with memory of each persistence and length one year."""
LONG_EDGE_WORLDS: Final = 25
"""Long worlds with memory of each persistence: they measure power, not a limit."""

COLUMNS: Final = (
    "world",
    "persistence",
    "bars",
    "index",
    "preset",
    "procedure",
    "strategy",
    "sharpe",
    "true_sharpe",
    "trades",
    "pbo",
    "dsr",
    "walk_efficiency",
    "walk_sharpe",
    "profit_share",
    "p_value",
    "leaky",
    "unstable",
)

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Plan:
    """A kind of world, how many of them, how long and with which budgets."""

    world: str
    worlds: int
    persistence: float = 0.0
    long: bool = False
    presets: tuple[str, ...] = ALL_PRESETS

    @property
    def key(self) -> str:
        """A stable name, which seeds its worlds."""
        return f"{self.world}{self.persistence:+g}{'-long' if self.long else ''}"


def plans(scale: float = 1.0) -> list[Plan]:
    """What is recorded: null worlds, worlds with memory, and longer ones of each."""

    def n(worlds: int) -> int:
        return max(1, round(worlds * scale))

    found = [Plan(world, n(NULL_WORLDS)) for world in NullWorld]
    found += [Plan(MEMORY, n(EDGE_WORLDS), p) for p in (0.5, 0.6, 0.7, 0.8, -1.0, -2.0)]
    found += [
        Plan(world, n(LONG_NULL_WORLDS), long=True, presets=("balanced",))
        for world in (NullWorld.RANDOM_WALK, NullWorld.BOOTSTRAP)
    ]
    found += [
        Plan(MEMORY, n(LONG_EDGE_WORLDS), p, long=True, presets=("balanced",))
        for p in (0.5, 0.6, 0.7, -1.0)
    ]
    return found


def _series() -> PriceSeries:
    sys.path.insert(0, str(TESTS))
    from support.worlds import bitcoin_daily  # noqa: PLC0415 - the tests' helpers

    return bitcoin_daily()


def _world(series: PriceSeries, plan: Plan, index: int) -> PriceSeries:
    rng = np.random.default_rng([SEED, zlib.crc32(plan.key.encode()), index])
    if plan.world == MEMORY:
        length = len(series.bars) * (LONG if plan.long else 1)
        return edge_series(series, persistence=plan.persistence, rng=rng, length=length)
    if plan.long:  # a null world as long as the long ones: a bootstrap or a random walk
        long = edge_series(series, persistence=0.0, rng=rng, length=len(series.bars) * LONG)
        if plan.world == NullWorld.BOOTSTRAP:
            return long
        return null_series(long, plan.world, rng=rng)
    return null_series(series, plan.world, rng=rng)


def _number(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{value:.6g}"


def _flag(value: bool | None) -> str:  # noqa: FBT001 - a cell
    return "" if value is None else str(int(value))


@dataclass(frozen=True, slots=True)
class _Where:
    plan: Plan
    index: int
    bars: int
    preset: str
    procedure: Procedure


def _row(where: _Where, name: str, test: StrategyRobustness) -> dict[str, str]:
    plan = where.plan
    diagnostics = test.diagnostics
    walk = diagnostics.walk_forward[0] if diagnostics.walk_forward else None
    sharpe = test.backtest.significance().sharpe
    return {
        "world": plan.world,
        "persistence": f"{plan.persistence:g}",
        "bars": str(where.bars),
        "index": str(where.index),
        "preset": where.preset,
        "procedure": str(where.procedure),
        "strategy": name,
        "sharpe": _number(None if sharpe is None else sharpe.point),
        "true_sharpe": "",
        "trades": str(len(test.backtest.trades)),
        "pbo": _number(diagnostics.pbo),
        "dsr": _number(diagnostics.dsr),
        "walk_efficiency": _number(None if walk is None else walk.efficiency),
        "walk_sharpe": _number(None if walk is None else walk.out_of_sample_sharpe),
        "profit_share": _number(diagnostics.profit_share),
        "p_value": _number(diagnostics.p_value),
        "leaky": _flag(diagnostics.leaky),
        "unstable": _flag(diagnostics.unstable),
    }


def record_world(plan: Plan, index: int) -> list[dict[str, str]]:
    """Every test of one world: each budget, each procedure."""
    series = _series()
    world = _world(series, plan, index)
    rows = []
    for preset in plan.presets:
        for procedure in Procedure:
            where = _Where(plan, index, len(world.bars), preset, procedure)
            tests = procedure_robustness(world, CLASSICS, procedure, budget=PRESETS[preset])
            rows += [_row(where, name, test) for name, test in tests]
    return rows


def true_sharpes(persistences: Sequence[float]) -> dict[str, dict[str, float | None]]:
    """Each classic's true Sharpe ratio in each world with memory, on long paths."""
    series = _series()
    return {
        f"{p:g}": edge_sharpes(series, CLASSICS, persistence=p, paths=16, length=4_000, seed=SEED)
        for p in persistences
    }


def _done(partial: Path) -> set[tuple[str, int]]:
    if not partial.exists():
        return set()
    with partial.open(encoding="utf-8") as lines:
        return {(entry["plan"], entry["index"]) for entry in map(json.loads, lines)}


def _recorded(
    pending: Sequence[tuple[Plan, int]], jobs: int
) -> Iterator[tuple[Plan, int, list[dict[str, str]]]]:
    """Each world as it is recorded: in this process with one job, else in a pool."""
    if jobs == 1:
        for plan, index in pending:
            yield plan, index, record_world(plan, index)
        return
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(record_world, p, i): (p, i) for p, i in pending}
        for future in as_completed(futures):
            plan, index = futures[future]
            yield plan, index, future.result()


def partial_path(out: Path) -> Path:
    """The file each world is appended to as it is recorded: the set's name, ``.jsonl``."""
    return out.with_name(out.name.split(".", 1)[0] + ".jsonl")


def record(out: Path, *, scale: float, jobs: int) -> int:
    """Record every world not yet in the partial file, then write the compressed CSV."""
    partial = partial_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    todo = [(p, i) for p in plans(scale) for i in range(p.worlds)]
    done = _done(partial)
    pending = [(p, i) for p, i in todo if (p.key, i) not in done]
    logger.info("calibration.start", worlds=len(todo), pending=len(pending), jobs=jobs)
    with partial.open("a", encoding="utf-8") as f:
        for finished, (plan, index, found) in enumerate(_recorded(pending, jobs), start=1):
            f.write(json.dumps({"plan": plan.key, "index": index, "rows": found}) + "\n")
            f.flush()
            logger.info("calibration.world", plan=plan.key, index=index, done=finished)
    edges = sorted({p.persistence for p in plans(scale) if p.world == MEMORY})
    truth = true_sharpes(edges)
    keys = {p.key for p in plans(scale)}
    rows: list[dict[str, str]] = []
    with partial.open(encoding="utf-8") as lines:
        for entry in map(json.loads, lines):
            if entry["plan"] in keys:
                rows.extend(entry["rows"])
    for row in rows:
        if row["world"] == MEMORY:
            row["true_sharpe"] = _number(truth[row["persistence"]][row["strategy"]])
    rows.sort(
        key=lambda r: (
            r["world"],
            float(r["persistence"]),
            int(r["bars"]),
            int(r["index"]),
            r["preset"],
            r["procedure"],
            r["strategy"],
        )
    )
    # No name and no time in the gzip header: the same rows give the same bytes.
    with (
        out.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed,
        io.TextIOWrapper(packed, encoding="utf-8", newline="") as target,
    ):
        writer = csv.DictWriter(target, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    logger.info("calibration.written", rows=len(rows), path=str(out))
    return 0


def _load(source: Path) -> list[CalibrationCase]:
    sys.path.insert(0, str(TESTS))
    from support.calibration import load_cases  # noqa: PLC0415 - the tests' helpers

    return load_cases(source)


def policy_literal(policy: VerdictPolicy) -> str:
    """The policy as it is written in ``verdict.py``."""
    weights = "\n".join(
        f"            Component.{c.name}: {w!r}," for c, w in policy.weights.items()
    )
    return (
        "CALIBRATED: Final = VerdictPolicy(\n"
        '    name="calibrated",\n'
        "    weights=MappingProxyType(\n"
        "        {\n"
        f"{weights}\n"
        "        }\n"
        "    ),\n"
        f"    robust_from={policy.robust_from},\n"
        f"    fragile_from={policy.fragile_from},\n"
        f"    cap_not_robust={policy.cap_not_robust},\n"
        f"    cap_overfit={policy.cap_overfit},\n"
        ")"
    )


def _float(value: float | None) -> str:
    if value is None:
        return "None"
    if math.isinf(value):
        return "math.inf" if value > 0 else "-math.inf"
    return repr(round(value, 4))


def _quoted(text: str) -> str:
    """A string literal as ``ruff format`` writes it, in double quotes."""
    return json.dumps(text)


def _approval(item: Approval) -> str:
    return (
        f"    Approval({_quoted(item.policy)}, {_quoted(item.preset)}, "
        f"Procedure.{item.procedure.name}, "
        f"{item.bars}, {_float(item.edge_from)}, {_float(item.edge_to)}, "
        f"{item.tested}, {item.approved}),"
    )


def _truth(item: WorldTruth) -> str:
    return (
        f"    WorldTruth({item.persistence!r}, {_quoted(item.strategy)}, "
        f"{_float(item.true_sharpe)}),"
    )


def measured_module(cases: Sequence[CalibrationCase]) -> str:
    """The generated module with what each policy approves on the half it was not chosen on."""
    worlds = {(c.world, c.persistence, c.bars, c.index) for c in cases}
    found = approvals(cases, [CALIBRATED, CRYPTOWORLD])
    lines = [
        '"""What the calibration of the robustness verdict measured (ADR-0058).',
        "",
        "Generated by ``just calibration`` from the SYNTHETIC calibration set",
        "(``tests/fixtures/synthetic/verdict_calibration.csv.gz``): what each policy calls",
        "*robust* on the half of the worlds the calibrated one was not chosen on. Do not edit",
        "by hand.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "import math",
        "from typing import Final",
        "",
        "from investinglab.domain.calibration import Approval, WorldTruth",
        "from investinglab.domain.null_worlds import Procedure",
        "",
        '__all__ = ["APPROVALS", "SET_TESTS", "SET_WORLDS", "TRUE_SHARPES"]',
        "",
        f"SET_WORLDS: Final = {len(worlds)}",
        '"""Worlds of the calibration set, both halves."""',
        f"SET_TESTS: Final = {len(cases)}",
        '"""Robustness tests of the calibration set, both halves."""',
        "",
        "TRUE_SHARPES: Final = (",
        *[_truth(item) for item in truths(cases)],
        ")",
        '"""Each strategy\'s true Sharpe ratio in each world with memory."""',
        "",
        "APPROVALS: Final = (",
        *[_approval(item) for item in found],
        ")",
        '"""What each policy approves, by budget, procedure, length and truth."""',
        "",
    ]
    return "\n".join(lines)


def publish(source: Path, target: Path) -> int:
    """Choose the policy, check it is the code's, and write what it approves."""
    cases = _load(source)
    chosen = calibrate_verdict(cases)
    if chosen.policy != CALIBRATED:
        logger.error(
            "calibration.policy_changed",
            write_in="analytics/validation/verdict.py",
            policy=policy_literal(chosen.policy),
            power=f"{chosen.power.approved}/{chosen.power.tested}",
        )
        return 1
    target.write_text(measured_module(cases), encoding="utf-8")
    logger.info("calibration.published", path=str(target), tests=len(cases))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments and record or publish."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    recording = commands.add_parser("record", help="record the calibration set (hours)")
    recording.add_argument("--out", type=Path, default=OUTPUT)
    recording.add_argument("--scale", type=float, default=1.0, help="share of the worlds")
    recording.add_argument("--jobs", type=int, default=4)
    publishing = commands.add_parser("publish", help="choose the policy and publish it")
    publishing.add_argument("--set", type=Path, default=OUTPUT, dest="source")
    publishing.add_argument("--out", type=Path, default=MEASURED)
    args = parser.parse_args(argv)
    if args.command == "record":
        return record(args.out, scale=args.scale, jobs=args.jobs)
    return publish(args.source, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
