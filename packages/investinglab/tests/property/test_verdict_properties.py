"""Properties of the robustness verdict, on SYNTHETIC diagnostics (ADR-0054)."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    FRAGILE_FROM,
    ROBUST_FROM,
    Verdict,
    WalkForwardEfficiency,
    robustness_verdict,
)

SHARES = st.floats(0.0, 1.0)
MAYBE = st.none() | SHARES
WALKS = st.lists(
    st.builds(WalkForwardEfficiency, st.floats(-1.0, 2.0), st.floats(-2.0, 3.0)), max_size=2
)
FLAGS = st.none() | st.booleans()


@given(
    pbo=MAYBE,
    dsr=MAYBE,
    walks=WALKS,
    profit=MAYBE,
    p=MAYBE,
    leaky=FLAGS,
    unstable=FLAGS,
)
def test_the_score_decides_the_verdict_unless_it_reads_the_future(
    *,
    pbo: float | None,
    dsr: float | None,
    walks: list[WalkForwardEfficiency],
    profit: float | None,
    p: float | None,
    leaky: bool | None,
    unstable: bool | None,
) -> None:
    found = robustness_verdict(
        pbo=pbo,
        dsr=dsr,
        walk_forward=walks,
        profit_share=profit,
        p_value=p,
        leaky=leaky,
        unstable=unstable,
    )

    assert 0 <= found.score <= 100
    assert all(0.0 <= v <= 1.0 for v in found.components.values())
    assert not set(found.weaknesses) & set(found.strengths)
    assert len(set(found.weaknesses)) == len(found.weaknesses)
    if leaky:
        assert found.verdict is Verdict.OVERFIT
        assert found.score <= 15
    elif found.score >= ROBUST_FROM:
        assert found.verdict is Verdict.ROBUST
    elif found.score >= FRAGILE_FROM:
        assert found.verdict is Verdict.FRAGILE
    else:
        assert found.verdict is Verdict.OVERFIT
    if pbo is not None and pbo > 0.5:
        assert found.verdict is not Verdict.ROBUST


@given(pbo=SHARES, worse=SHARES, dsr=SHARES, p=SHARES, profit=SHARES)
def test_more_overfitting_never_scores_higher(
    pbo: float, worse: float, dsr: float, p: float, profit: float
) -> None:
    low, high = sorted((pbo, worse))

    better = robustness_verdict(pbo=low, dsr=dsr, p_value=p, profit_share=profit)
    poorer = robustness_verdict(pbo=high, dsr=dsr, p_value=p, profit_share=profit)

    assert poorer.score <= better.score


@given(pbo=SHARES, dsr=SHARES, other=SHARES, p=SHARES, q=SHARES)
def test_a_stronger_deflated_sharpe_or_permutation_never_scores_lower(
    pbo: float, dsr: float, other: float, p: float, q: float
) -> None:
    low_dsr, high_dsr = sorted((dsr, other))
    low_p, high_p = sorted((p, q))

    weaker = robustness_verdict(pbo=pbo, dsr=low_dsr, p_value=high_p)
    stronger = robustness_verdict(pbo=pbo, dsr=high_dsr, p_value=low_p)

    assert stronger.score >= weaker.score
