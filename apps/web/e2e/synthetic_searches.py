"""Record SYNTHETIC Laboratory searches for the end-to-end tests (never real searches).

Usage: ``uv run python e2e/synthetic_searches.py``, after ``investinglab-api db upgrade``,
with the API's environment (``INVESTINGLAB_API_DATABASE_URL`` and the SYNTHETIC price files
of ``synthetic_data.py``). A Laboratory search on these bars keeps no strategy, so the screens that
read saved strategies would have none: this records, for the local owner, three searches as
the Laboratory would have kept them, with every figure measured on the SYNTHETIC bars by the
same backtest, and each strategy validated exactly when its holdout Sharpe ratio is positive.
On these bars strategies are validated in two markets, so the champions can be held
together; the same strategy is kept by two searches of one market, as happens when a market
is searched again. Run again on the same database, it records nothing.
"""

from __future__ import annotations

import asyncio

from investinglab.analytics.search import STRATEGIES, SearchDirection
from investinglab.domain import backtest_strategy, market_costs
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.time import Frequency
from investinglab.toolkit import Toolkit
from investinglab_api.persistence.database import Database
from investinglab_api.persistence.searches import SqlSearchRegistry
from investinglab_api.settings import ApiSettings

SEARCHES = (
    ("IBE.MC", ("sma_crossover", "ema_trend")),
    ("BBVA.MC", ("sma_crossover",)),
    ("BBVA.MC", ("sma_crossover", "ema_trend")),  # searched again: the same strategy kept twice
)
"""Each SYNTHETIC search: its market and the classics it kept, best first."""
SEARCHED, HOLDOUT, FORWARD = 900, 250, 120
"""Sessions searched, the last of them held out, and the sessions after the search ended."""


def _kept(symbol: str, name: str, toolkit: Toolkit) -> KeptStrategy:
    """What a search of ``symbol`` would have kept of the classic ``name``, measured."""
    series = toolkit.series(symbol)
    days = series.bars.index
    searched = series.between(days[-FORWARD - SEARCHED], days[-FORWARD - 1])
    holdout = backtest_strategy(
        searched,
        STRATEGIES[name].spec,
        costs=market_costs(searched, None),
        trade_from=days[-FORWARD - HOLDOUT],
    )
    sharpe = holdout.sharpe() if holdout.trades else None
    return KeptStrategy(
        strategy=STRATEGIES[name].spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.25,
        score=55,
        holdout_sharpe=sharpe,
        holdout_return=holdout.total_return,
        holdout_trades=len(holdout.trades),
    )


def _search(symbol: str, names: tuple[str, ...], toolkit: Toolkit) -> SearchRecord:
    days = toolkit.series(symbol).bars.index
    kept = tuple(_kept(symbol, name, toolkit) for name in names)
    return SearchRecord(
        symbol=symbol,
        frequency=Frequency.DAY_1,
        start=days[-FORWARD - SEARCHED],
        end=days[-FORWARD - 1],
        holdout_start=days[-FORWARD - HOLDOUT],
        preset="fast",
        seed=7,
        direction=SearchDirection.LONG,
        tried=120,
        prior_tried=0,
        refused=0,
        gated=len(kept),
        finalists=tuple(k.definition_hash for k in kept),
        strategies=kept,
    )


async def main() -> None:
    """Record the SYNTHETIC searches once for the local owner."""
    settings = ApiSettings()
    if settings.database_url is None:
        msg = "Set INVESTINGLAB_API_DATABASE_URL: the searches are recorded in the database."
        raise SystemExit(msg)
    database = Database(settings.database_url.get_secret_value())
    registry = SqlSearchRegistry(database)
    owner = settings.local_owner
    try:
        if await registry.families(owner):
            return  # recorded before, or searched since: never twice
        with Toolkit.from_settings() as toolkit:
            searches = [_search(symbol, names, toolkit) for symbol, names in SEARCHES]
        for search in searches:
            await registry.record(owner, search)
    finally:
        await database.dispose()


if __name__ == "__main__":
    from investinglab_api.loops import loop_factory

    asyncio.run(main(), loop_factory=loop_factory())
