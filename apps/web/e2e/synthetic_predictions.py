"""Record SYNTHETIC resolved predictions for the end-to-end tests (never real calls).

Usage: ``uv run python e2e/synthetic_predictions.py``, after ``investinglab-api db upgrade``,
with the API's environment (``INVESTINGLAB_API_DATABASE_URL`` and the SYNTHETIC price files
of ``synthetic_data.py``). A call asked for on the screen is about a bar that has not closed
yet, so the record would have nothing resolved to score. This makes, for the local owner,
the calls the direction model would have made on the last :data:`CALLS` sessions of
:data:`SYMBOL`, walking forward: each model is fitted only on the bars up to the one it calls,
and each call is resolved on the SYNTHETIC closes by the same function the worker uses. Run
again on the same database, it records nothing.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta

import pandas as pd

from investinglab.domain.predictions import PredictionRecord, forecast, outcome_closes, resolve
from investinglab.toolkit import Toolkit
from investinglab_api.persistence.database import Database
from investinglab_api.persistence.predictions import SqlPredictionStore
from investinglab_api.settings import ApiSettings

SYMBOL = "^GSPC"
"""A SYNTHETIC market with highs and lows, which the screens' own calls do not use."""
CALLS = 16
"""Sessions called, one ahead each: their spans touch, none overlaps."""
HISTORY = 500
"""Sessions each model is fitted on: enough for its out-of-sample split, quick to fit."""
ALPHA = 0.4
"""A wide conformal error rate, so that the model decides some calls instead of abstaining."""
PROCESSES = 4


def _call(position: int) -> PredictionRecord | None:
    """The call the model would have made on the session ``position`` from the end."""
    with Toolkit.from_settings() as toolkit:
        series = toolkit.series(SYMBOL)
    days = series.bars.index
    last = len(days) - 1 - position
    called = pd.Timestamp(days[last])
    made_at = datetime(called.year, called.month, called.day, 22, tzinfo=UTC) + timedelta(days=1)
    found = forecast(
        series.between(days[last - HISTORY], days[last]), horizon=1, alpha=ALPHA, made_at=made_at
    )
    return found.record


async def main() -> None:
    """Record the SYNTHETIC calls once for the local owner, each with its outcome."""
    settings = ApiSettings()
    if settings.database_url is None:
        msg = "Set INVESTINGLAB_API_DATABASE_URL: the calls are recorded in the database."
        raise SystemExit(msg)
    database = Database(settings.database_url.get_secret_value())
    store = SqlPredictionStore(database)
    owner = settings.local_owner
    try:
        if await store.history(owner, symbol=SYMBOL):
            return  # recorded before: never twice
        with ProcessPoolExecutor(PROCESSES) as pool:
            records = list(pool.map(_call, range(CALLS, 0, -1)))
        with Toolkit.from_settings() as toolkit:
            closes = outcome_closes(toolkit.series(SYMBOL))
        for record in records:
            if record is None:
                continue
            stored, _ = await store.record(owner, record)
            await store.settle(owner, stored.id, resolve(record, closes))
    finally:
        await database.dispose()


if __name__ == "__main__":
    from investinglab_api.loops import loop_factory

    asyncio.run(main(), loop_factory=loop_factory())
