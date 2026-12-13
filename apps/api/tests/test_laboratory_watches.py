"""The markets the Laboratory searches every night, over HTTP (ADR-0077).

The nights themselves are the worker's (``test_worker.py`` runs them on PostgreSQL); here a
night is run straight on the in-memory store, over SYNTHETIC symbols.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from investinglab_api.app import create_app
from investinglab_api.schemas.laboratory import LaboratoryIn
from investinglab_api.settings import ApiSettings
from support.repositories import InMemoryJobRepository, InMemoryWatchStore

if TYPE_CHECKING:
    from investinglab.config import Settings
    from investinglab.toolkit import AsyncToolkit

URL = "/api/v1/laboratory/watches"


def _owner(client: TestClient) -> str:
    owner: str = client.app.state.settings.local_owner  # type: ignore[attr-defined]
    return owner


def test_a_watched_market_is_searched_from_the_next_night(
    client: TestClient, watches: InMemoryWatchStore
) -> None:
    before = datetime.now(UTC)

    created = client.post(
        URL,
        json={"symbol": " itx.mc", "preset": "balanced", "direction": "short", "commission_bps": 5},
    )

    assert created.status_code == 201
    body = created.json()
    assert (body["symbol"], body["frequency"], body["preset"], body["direction"]) == (
        "ITX.MC",
        "1d",
        "balanced",
        "short",
    )
    assert (body["commission_bps"], body["initial_capital"], body["profile"]) == (5, 10_000, None)
    assert (body["nights"], body["skipped"], body["last_night"], body["last_job"]) == (
        0,
        0,
        None,
        None,
    )
    night = datetime.fromisoformat(body["next_night"])
    assert night.timetz() == time(1, 0, tzinfo=UTC)
    assert before < night <= before + timedelta(days=1)
    assert watches.armed == {UUID(body["id"]): (_owner(client), night)}
    assert created.headers["Location"].endswith(f"{URL}/{body['id']}")
    assert client.get(created.headers["Location"]).json() == body
    listed = client.get(URL).json()
    assert listed == {"nightly_at": "01:00:00", "watches": [body]}


def test_watching_a_market_again_replaces_what_it_is_searched_with(client: TestClient) -> None:
    first = client.post(URL, json={"symbol": "ITX.MC"}).json()

    again = client.post(URL, json={"symbol": "itx.mc", "preset": "thorough"})
    other = client.post(URL, json={"symbol": "ITX.MC", "frequency": "1h"})

    assert again.status_code == 200
    assert (again.json()["id"], again.json()["preset"]) == (first["id"], "thorough")
    assert again.json()["next_night"] == first["next_night"]
    assert other.status_code == 201
    assert [w["frequency"] for w in client.get(URL).json()["watches"]] == ["1d", "1h"]


def test_each_night_queues_an_ordinary_search_of_the_laboratory(
    client: TestClient, watches: InMemoryWatchStore, jobs: InMemoryJobRepository
) -> None:
    body = client.post(URL, json={"symbol": "SAN.MC", "slippage_bps": 2.5}).json()
    tomorrow = datetime.fromisoformat(body["next_night"]) + timedelta(days=1)
    assert client.portal is not None

    firing = client.portal.call(
        lambda: watches.fire(_owner(client), UUID(body["id"]), seed=42, next_night=tomorrow)
    )

    assert firing is not None
    assert firing.job is not None
    job = client.get(f"/api/v1/jobs/{firing.job.id}").json()
    assert (job["kind"], job["status"]) == ("laboratory", "queued")
    search = LaboratoryIn.model_validate(job["parameters"])  # what the worker will run
    assert (search.symbol, search.seed, search.slippage_bps, search.start, search.end) == (
        "SAN.MC",
        42,
        2.5,
        None,
        None,
    )
    assert jobs.queue == [(_owner(client), firing.job.id)]
    watched = client.get(f"{URL}/{body['id']}").json()
    assert (watched["nights"], watched["last_job"]) == (1, str(firing.job.id))
    assert datetime.fromisoformat(watched["next_night"]) == tomorrow


def test_a_market_is_no_longer_watched(client: TestClient) -> None:
    body = client.post(URL, json={"symbol": "ITX.MC"}).json()

    removed = client.delete(f"{URL}/{body['id']}")

    assert removed.status_code == 204
    assert client.get(URL).json()["watches"] == []
    for response in (client.get(f"{URL}/{body['id']}"), client.delete(f"{URL}/{body['id']}")):
        assert response.status_code == 404
        assert response.json()["type"].endswith("#not-found")


def test_a_watch_that_could_not_be_searched_is_refused(client: TestClient) -> None:
    for body in (
        {"symbol": ""},
        {"symbol": "ITX.MC", "preset": "endless"},
        {"symbol": "ITX.MC", "seed": 7},  # each night has its own
        {"symbol": "ITX.MC", "start": "2020-01-01"},  # each night searches the whole history
        {"symbol": "ITX.MC", "initial_capital": 0},
        {"symbol": "ITX.MC", "profile": "nowhere"},
    ):
        assert client.post(URL, json=body).status_code == 422, body
    assert client.get(f"{URL}/not-an-id").status_code == 422
    assert client.get(URL).json()["watches"] == []


def test_the_nights_follow_the_time_set_for_them(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    store = InMemoryWatchStore(InMemoryJobRepository())
    settings = ApiSettings(nightly_at=time(22, 30))
    app = create_app(settings, core_settings=core_settings, toolkit=toolkit, watch_store=store)

    with TestClient(app) as client:
        body = client.post(URL, json={"symbol": "BTC/USDT"}).json()
        listed = client.get(URL).json()

    assert datetime.fromisoformat(body["next_night"]).timetz() == time(22, 30, tzinfo=UTC)
    assert listed["nightly_at"] == "22:30:00"


def test_another_owners_watches_do_not_exist(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    store = InMemoryWatchStore(InMemoryJobRepository())

    def app(owner: str) -> TestClient:
        settings = ApiSettings(local_owner=owner)
        return TestClient(
            create_app(settings, core_settings=core_settings, toolkit=toolkit, watch_store=store)
        )

    with app("alice") as alice, app("bob") as bob:
        body = alice.post(URL, json={"symbol": "ITX.MC"}).json()

        assert bob.get(URL).json()["watches"] == []
        assert bob.get(f"{URL}/{body['id']}").status_code == 404
        assert bob.delete(f"{URL}/{body['id']}").status_code == 404
        assert alice.get(f"{URL}/{body['id']}").status_code == 200


def test_without_a_database_no_market_is_watched(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        responses = [
            c.get(URL),
            c.post(URL, json={"symbol": "ITX.MC"}),
            c.get(f"{URL}/{uuid4()}"),
            c.delete(f"{URL}/{uuid4()}"),
        ]

    for response in responses:
        assert response.status_code == 503
        assert response.json()["type"].endswith("#persistence-not-configured")
