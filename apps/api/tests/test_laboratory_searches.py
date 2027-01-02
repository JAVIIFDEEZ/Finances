"""The Laboratory's searches over HTTP: each one counts for the next of its market (ADR-0076).

The searches are recorded by the worker (``test_backtests.py`` runs them); here they are
written straight into the in-memory registry, as SYNTHETIC records.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
from fastapi.testclient import TestClient

from investinglab.analytics.search import STRATEGIES, SearchDirection
from investinglab.domain.laboratory import SearchRecord
from investinglab.domain.time import Frequency
from investinglab_api.app import create_app
from investinglab_api.settings import ApiSettings
from support.repositories import InMemorySearchRegistry

if TYPE_CHECKING:
    from investinglab.config import Settings
    from investinglab.toolkit import AsyncToolkit

URL = "/api/v1/laboratory/searches"
EMA = STRATEGIES["ema_trend"].spec.definition_hash


def _search(**changes: object) -> SearchRecord:
    fields: dict[str, object] = {
        "symbol": "BTC/USDT",
        "frequency": Frequency.DAY_1,
        "start": pd.Timestamp("2020-01-01"),
        "end": pd.Timestamp("2024-12-31"),
        "holdout_start": pd.Timestamp("2024-01-01"),
        "preset": "fast",
        "seed": 42,
        "direction": SearchDirection.LONG,
        "tried": 180,
        "prior_tried": 0,
        "refused": 3,
        "gated": 2,
        "finalists": (EMA,),
        **changes,
    }
    return SearchRecord(**fields)  # type: ignore[arg-type]


def _record(client: TestClient, searches: InMemorySearchRegistry, search: SearchRecord) -> None:
    owner: str = client.app.state.settings.local_owner  # type: ignore[attr-defined]
    assert client.portal is not None
    client.portal.call(searches.record, owner, search)


def test_the_searches_are_listed_with_what_each_market_has_tried(
    client: TestClient, searches: InMemorySearchRegistry
) -> None:
    _record(client, searches, _search())
    _record(client, searches, _search(symbol="ETH/USDT", tried=50))
    _record(client, searches, _search(seed=7, prior_tried=180, tried=20, finalists=()))
    _record(client, searches, _search(frequency=Frequency.HOUR_4, tried=70))

    listed = client.get(URL)

    assert listed.status_code == 200
    body = listed.json()
    assert [(f["symbol"], f["frequency"], f["searches"], f["tried"]) for f in body["families"]] == [
        ("BTC/USDT", "4h", 1, 70),
        ("BTC/USDT", "1d", 2, 200),
        ("ETH/USDT", "1d", 1, 50),
    ]
    newest = body["searches"][1]
    assert (newest["seed"], newest["tried"], newest["prior_tried"]) == (7, 20, 180)
    assert (newest["start"], newest["holdout_start"], newest["end"]) == (
        "2020-01-01",
        "2024-01-01",
        "2024-12-31",
    )
    assert (newest["preset"], newest["direction"], newest["finalists"]) == ("fast", "long", [])
    assert body["searches"][-1]["finalists"] == [EMA]


def test_the_searches_of_one_market(client: TestClient, searches: InMemorySearchRegistry) -> None:
    _record(client, searches, _search())
    _record(client, searches, _search(symbol="ETH/USDT"))
    _record(client, searches, _search(frequency=Frequency.HOUR_4))

    daily = client.get(URL, params={"symbol": " btc/usdt", "frequency": "1d"}).json()
    newest = client.get(URL, params={"limit": 1}).json()

    assert [(s["symbol"], s["frequency"]) for s in daily["searches"]] == [("BTC/USDT", "1d")]
    assert [(f["symbol"], f["frequency"]) for f in daily["families"]] == [("BTC/USDT", "1d")]
    assert [s["frequency"] for s in newest["searches"]] == ["4h"]
    assert len(newest["families"]) == 3  # every market, whatever the limit


def test_a_listing_out_of_range_is_refused(client: TestClient) -> None:
    for params in ({"limit": 0}, {"limit": 501}, {"symbol": ""}, {"frequency": "2d"}):
        assert client.get(URL, params=params).status_code == 422


def test_another_owners_searches_do_not_exist(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    searches = InMemorySearchRegistry()

    def app(owner: str) -> TestClient:
        settings = ApiSettings(local_owner=owner)
        return TestClient(
            create_app(
                settings, core_settings=core_settings, toolkit=toolkit, search_registry=searches
            )
        )

    with app("alice") as alice, app("bob") as bob:
        _record(alice, searches, _search())

        assert len(alice.get(URL).json()["searches"]) == 1
        assert bob.get(URL).json() == {"families": [], "searches": []}


def test_without_a_database_the_searches_are_unavailable(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        response = c.get(URL)

    assert response.status_code == 503
    assert response.json()["type"].endswith("#persistence-not-configured")
