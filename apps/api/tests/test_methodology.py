"""Every figure of a response has its note of the methodology (ADR-0057)."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import typing
from typing import TYPE_CHECKING

from fastapi import APIRouter
from fastapi.routing import APIRoute
from pydantic import BaseModel

import investinglab_api.routers
import investinglab_api.schemas
from investinglab.analytics.validation import CALIBRATED
from investinglab.reporting.methodology import METHODOLOGY
from investinglab_api.schemas.methodology import FIGURES, NOT_FIGURES

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

    from fastapi.testclient import TestClient

_NUMBERS = (int, float, type(None))


def _modules(package: ModuleType) -> Iterator[ModuleType]:
    for module in pkgutil.iter_modules(package.__path__):
        yield importlib.import_module(f"{package.__name__}.{module.name}")


def _schemas() -> dict[str, type[BaseModel]]:
    """Every model the API's schemas define, by name."""
    return {
        name: value
        for module in _modules(investinglab_api.schemas)
        for name, value in vars(module).items()
        if inspect.isclass(value) and issubclass(value, BaseModel)
    }


def _models(annotation: object) -> Iterator[type[BaseModel]]:
    if inspect.isclass(annotation) and issubclass(annotation, BaseModel):
        yield annotation
        return
    for argument in typing.get_args(annotation):
        yield from _models(argument)


def _responses() -> set[type[BaseModel]]:
    """Every model a response of the API can carry, nested ones included."""
    pending = [
        model
        for module in _modules(investinglab_api.routers)
        for route in getattr(module, "router", APIRouter()).routes
        if isinstance(route, APIRoute)
        for model in _models(route.response_model)
    ]
    seen: set[type[BaseModel]] = set()
    while pending:
        model = pending.pop()
        if model in seen:
            continue
        seen.add(model)
        for field in model.model_fields.values():
            pending.extend(_models(field.annotation))
    return seen


def _numeric(model: type[BaseModel]) -> list[str]:
    """The fields of ``model`` that hold a number (``bool`` is not one)."""
    names = []
    for name, field in model.model_fields.items():
        annotation = field.annotation
        arguments = typing.get_args(annotation)
        if annotation in (int, float) or (
            arguments and all(argument in _NUMBERS for argument in arguments)
        ):
            names.append(name)
    return names


def _covers(entries: typing.Iterable[str], schema: str, field: str) -> bool:
    return schema in entries or f"{schema}.{field}" in entries


def test_every_numeric_field_of_a_response_is_a_figure_or_says_why_not() -> None:
    responses = _responses()
    missing, twice = [], []
    assert {"MetricsOut", "BacktestOut", "VerdictOut", "SimulationOut"} <= {
        model.__name__ for model in responses
    }
    for model in sorted(responses, key=lambda m: m.__name__):
        for field in _numeric(model):
            figure = _covers(FIGURES, model.__name__, field)
            other = _covers(NOT_FIGURES, model.__name__, field)
            if not figure and not other:
                missing.append(f"{model.__name__}.{field}")
            if figure and other:
                twice.append(f"{model.__name__}.{field}")

    assert not missing, f"add them to FIGURES (with a note) or to NOT_FIGURES: {missing}"
    assert not twice, f"a field is a figure or it is not: {twice}"


def test_every_entry_names_a_numeric_field_that_exists() -> None:
    schemas = _schemas()
    for entry in [*FIGURES, *NOT_FIGURES]:
        name, _, field = entry.partition(".")
        assert name in schemas, f"{entry}: no schema {name}"
        numeric = _numeric(schemas[name])
        assert numeric, f"{entry}: {name} has no numeric field"
        assert not field or field in numeric, f"{entry}: no numeric field {field}"


def test_every_figure_points_at_a_note_and_every_note_is_used_or_general() -> None:
    general = {
        "null_worlds",  # explains the verdict's calibration: no field carries it
        "retest_cascade",  # explains how the retests are read together: their checks are booleans
        "statement_publication",  # explains when each period became public: a date, not a number
        "issuer_profile",  # explains who the issuer is: names, classes and filings, no number
        "dossier_reproduced",  # whether a dossier reproduces its holdout: a boolean
    }

    assert set(FIGURES.values()) <= set(METHODOLOGY)
    assert set(METHODOLOGY) - set(FIGURES.values()) == general


def test_the_methodology_is_served_in_both_languages(client: TestClient) -> None:
    spanish = client.get("/api/v1/methodology").json()
    english = client.get("/api/v1/methodology", params={"language": "en"}).json()

    assert [note["key"] for note in spanish] == list(METHODOLOGY)
    assert [note["key"] for note in english] == list(METHODOLOGY)
    sharpe = next(note for note in spanish if note["key"] == "sharpe")
    assert sharpe["title"] == "Ratio de Sharpe"
    assert sharpe["area"] == "risk"
    assert sharpe["area_title"] == "Riesgo"
    assert "MetricsOut.sharpe_ratio" in sharpe["figures"]
    assert sharpe["decisions"] == [
        {"number": 13, "document": "docs/adr/0013-risk-metrics-and-portfolio-engine.md"}
    ]
    assert sharpe["references"]
    english_sharpe = next(note for note in english if note["key"] == "sharpe")
    assert english_sharpe["title"] == "Sharpe ratio"
    assert english_sharpe["area_title"] == "Risk"
    assert english_sharpe["figures"] == sharpe["figures"]
    assert client.get("/api/v1/methodology", params={"language": "fr"}).status_code == 422


def test_the_calibration_of_the_verdict_is_served_with_both_policies(client: TestClient) -> None:
    found = client.get("/api/v1/methodology/calibration").json()

    assert [policy["name"] for policy in found["policies"]] == ["calibrated", "cryptoworld"]
    calibrated, theirs = found["policies"]
    assert (calibrated["robust_from"], calibrated["fragile_from"]) == (
        CALIBRATED.robust_from,
        CALIBRATED.fragile_from,
    )
    assert theirs["weights"]["pbo"] == 0.3
    assert found["limit"] == 0.05
    assert found["worlds"] > 0
    truths = {approval["truth"] for approval in found["approvals"]}
    assert truths == {"null", "losing", "edge"}
    for approval in found["approvals"]:
        assert approval["low"] <= approval["rate"] <= approval["high"]
        if approval["truth"] == "null":
            assert approval["edge_from"] is approval["edge_to"] is None
        if approval["truth"] == "losing":
            assert approval["edge_from"] is None  # below 0, with no lower end
            assert approval["edge_to"] == 0
    open_ended = [a for a in found["approvals"] if a["truth"] == "edge" and a["edge_to"] is None]
    assert open_ended  # the strongest band has no upper end
    assert all(truth["true_sharpe"] is not None for truth in found["truths"])
