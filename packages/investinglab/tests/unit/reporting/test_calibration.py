"""The page of the documentation on the verdict's calibration, published as measured (ADR-0058)."""

from __future__ import annotations

from pathlib import Path

from investinglab.analytics.validation import CALIBRATED
from investinglab.reporting.calibration import main, render_calibration

REPOSITORY = Path(__file__).resolve().parents[5]


def test_the_published_page_is_up_to_date() -> None:
    published = (REPOSITORY / "docs" / "guide" / "calibration.md").read_text(encoding="utf-8")

    assert published == render_calibration(), "run `uv run just calibration`"


def test_the_page_gives_the_policy_its_errors_and_how_much_data_it_takes() -> None:
    text = render_calibration()

    assert text.startswith("# Calibración del veredicto de robustez")
    for heading in ("## La política", "## Cuántos datos hacen falta", "## Los mundos con memoria"):
        assert heading in text
    assert f"| Robusta desde | {CALIBRATED.robust_from} | 70 |" in text
    assert "## Falsos positivos: lo que aprueba sin ventaja (396)" in text
    assert "## Potencia: lo que aprueba cuando hay ventaja (1188)" in text
    assert "SINTÉTICOS" in text
    assert "Un control con peso 0 no cuenta en la puntuación" in text  # some weigh nothing


def test_the_page_reads_in_english_too(tmp_path: Path) -> None:
    english = render_calibration("en")
    target = tmp_path / "calibration.md"

    assert english.startswith("# Calibration of the robustness verdict")
    assert "## How much data it takes" in english
    assert main([str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_calibration()
