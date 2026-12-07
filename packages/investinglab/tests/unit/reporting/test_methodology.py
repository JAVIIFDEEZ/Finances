"""The methodology: one bilingual note per figure, published as it is (ADR-0057)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from investinglab.reporting.methodology import (
    _NOTES,
    AREA_TITLES,
    DECISIONS,
    METHODOLOGY,
    Area,
    MethodNote,
    decision_path,
    main,
    render_methodology,
)

REPOSITORY = Path(__file__).resolve().parents[5]
ADRS = {int(path.name[:4]) for path in (REPOSITORY / "docs" / "adr").glob("[0-9]*-*.md")}
PARTS = ("title", "definition", "method", "limits")


def test_every_note_has_its_own_key() -> None:
    assert len(METHODOLOGY) == len(_NOTES)
    assert all(key == note.key for key, note in METHODOLOGY.items())
    assert all(re.fullmatch(r"[a-z][a-z_]*", key) for key in METHODOLOGY)


def test_the_notes_are_read_area_by_area() -> None:
    areas = [note.area for note in METHODOLOGY.values()]

    assert areas == sorted(areas, key=list(Area).index)
    assert set(AREA_TITLES) == set(Area)


@pytest.mark.parametrize("note", list(METHODOLOGY.values()), ids=list(METHODOLOGY))
def test_every_note_says_each_part_in_both_languages(note: MethodNote) -> None:
    for part in PARTS:
        spanish, english = note.text(part, "es"), note.text(part, "en")
        assert spanish.strip() == spanish, f"{part} has stray spaces"
        assert spanish
        assert english
        assert "{" not in spanish + english, f"{part} has a placeholder"
    for part in PARTS[1:]:
        assert note.text(part, "es") != note.text(part, "en"), f"{part} is not translated"
        assert note.text(part, "es").endswith("."), f"{part} in Spanish ends without a period"
        assert note.text(part, "en").endswith("."), f"{part} in English ends without a period"


@pytest.mark.parametrize("note", list(METHODOLOGY.values()), ids=list(METHODOLOGY))
def test_every_reference_is_dated_and_every_decision_exists(note: MethodNote) -> None:
    assert set(note.adrs) <= ADRS, f"no such ADR: {set(note.adrs) - ADRS}"
    assert set(note.adrs) <= set(DECISIONS), f"add to DECISIONS: {set(note.adrs) - set(DECISIONS)}"
    assert list(note.adrs) == sorted(set(note.adrs))
    for reference in note.references:
        assert re.search(r"\((19|20)\d\d\)", reference), reference
        assert reference.endswith("."), reference


def test_every_decision_points_at_its_document() -> None:
    for number, name in DECISIONS.items():
        assert name.startswith(f"{number:04d}-")
        assert (REPOSITORY / decision_path(number)).is_file(), decision_path(number)
    cited = {number for note in METHODOLOGY.values() for number in note.adrs}
    assert set(DECISIONS) == cited, "DECISIONS lists only the decisions a note cites"


def test_the_published_methodology_is_up_to_date() -> None:
    published = (REPOSITORY / "docs" / "guide" / "methodology.md").read_text(encoding="utf-8")

    assert published == render_methodology(), "run `uv run just methodology`"


def test_the_methodology_reads_in_english_too() -> None:
    text = render_methodology("en")

    assert text.startswith("# Methodology")
    assert "## Robustness" in text
    assert "### Deflated Sharpe ratio (DSR) {#deflated_sharpe}" in text
    assert "**What it does not say.**" in text
    assert "ADR-0053" in text


def test_the_command_writes_the_catalogue(tmp_path: Path) -> None:
    target = tmp_path / "methodology.md"

    assert main([str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_methodology()
