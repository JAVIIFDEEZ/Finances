"""The calibration scores many tests at once exactly as the verdict scores one (ADR-0058)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    CRYPTOWORLD,
    Component,
    Diagnostics,
    VerdictPolicy,
    WalkForwardEfficiency,
)
from investinglab.analytics.validation.calibration import DiagnosticArrays, relative_caps

PROBABILITIES = st.none() | st.floats(0.0, 1.0)
WALKS = st.lists(
    st.builds(
        WalkForwardEfficiency,
        efficiency=st.floats(-2.0, 3.0),
        out_of_sample_sharpe=st.floats(-2.0, 2.0),
    ),
    max_size=2,
).map(tuple)
DIAGNOSTICS = st.builds(
    Diagnostics,
    pbo=PROBABILITIES,
    dsr=PROBABILITIES,
    walk_forward=WALKS,
    profit_share=PROBABILITIES,
    p_value=st.none() | st.floats(0.001, 1.0),
    leaky=st.none() | st.booleans(),
    unstable=st.none() | st.booleans(),
)


@st.composite
def policies(draw: st.DrawFn) -> VerdictPolicy:
    """A policy of the calibration's grid: weights in twentieths, caps below its verdicts."""
    parts = draw(
        st.lists(st.integers(0, 20), min_size=4, max_size=4).filter(lambda p: sum(p) <= 20)
    )
    weights = [*parts, 20 - sum(parts)]
    robust = draw(st.integers(2, 100))
    fragile = draw(st.integers(1, robust - 1))
    return relative_caps(
        VerdictPolicy(
            name="drawn",
            weights=dict(zip(Component, (w / 20 for w in weights), strict=True)),
            robust_from=robust,
            fragile_from=fragile,
            permutation_alpha=draw(st.sampled_from([0.05, 0.10, 0.20])),
            cap_not_robust=robust - 1,
            cap_overfit=fragile - 1,
        )
    )


@settings(max_examples=150)
@given(st.lists(DIAGNOSTICS, min_size=1, max_size=40), st.one_of(st.just(CRYPTOWORLD), policies()))
def test_the_vectorised_verdict_is_the_scalar_one(
    measured: list[Diagnostics], policy: VerdictPolicy
) -> None:
    arrays = DiagnosticArrays.of(measured)

    scores = arrays.scores(policy)
    verdicts = arrays.verdicts(policy)

    for diagnostics, score, verdict in zip(measured, scores, verdicts, strict=True):
        expected = diagnostics.verdict(policy)
        assert (int(score), str(verdict)) == (expected.score, str(expected.verdict))
