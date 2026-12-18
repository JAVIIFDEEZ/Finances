import { describe, expect, it } from "vitest";

import { formatter } from "@/lib/i18n/format";
import { COMPONENTS, comparedWith, componentScore, findingValues, nullView, verdictTone, worstDrift, type Permutation, type Robustness } from "@/lib/util/robustness";

const fmt = formatter("es");

/** The parts of an answer these functions read (the rest of the shape is the API's). */
function answer(overrides: Partial<Robustness> = {}): Robustness {
  return {
    verdict: {
      score: 62,
      verdict: "fragile",
      weaknesses: ["not_significant"],
      strengths: ["low_pbo"],
      components: { pbo: 0.8, dsr: 0.645, permutation: 0 },
      policy: "calibrated",
      weights: { pbo: 0.2, dsr: 0.4, walk_forward: 0.2, bootstrap: 0.1, permutation: 0.1 },
      robust_from: 70,
      fragile_from: 45,
    },
    trials: "neighbours",
    overfitting: { pbo: 0.2, partitions: 10, combinations: 252, configurations: 16 },
    deflated: { dsr: 0.645, sharpe: 0.04, threshold: 0.01, trials: 15, sampled: 15 },
    walk_forward: { efficiency: 0.42, in_sample_sharpe: 1.2, out_of_sample_sharpe: 0.5, folds: [] },
    bootstrap: { simulations: 800, profit_share: 0.37, return_p5: -0.2, return_p50: 0.01, return_p95: 0.3, drawdown_p50: 0.1, drawdown_p95: 0.3 },
    permutation: { observed: 0.9, p_value: 0.31, permutations: 120, untraded: 3 },
    bias: {
      leaky: false,
      checked: 40,
      leaks: 0,
      unstable: true,
      drift: [
        { indicator: "PRICE", max_drift: 0, unstable: false },
        { indicator: "RSI(14)", max_drift: 0.17, unstable: true },
        { indicator: "SMA(300)", max_drift: null, unstable: null },
      ],
    },
    ...overrides,
  } as Robustness;
}

describe("robustness", () => {
  it("wears the colour of what the verdict means for whoever would trade it", () => {
    expect([verdictTone("robust"), verdictTone("fragile"), verdictTone("overfit")]).toEqual(["good", "warning", "critical"]);
  });

  it("names the indicator that drifts most, and none when none was measured", () => {
    expect(worstDrift(answer())).toEqual({ indicator: "RSI(14)", drift: 0.17 });
    expect(worstDrift(answer({ bias: { leaky: null, checked: 0, leaks: 0, unstable: null, drift: [] } }))).toBeNull();
  });

  it("phrases each finding with its own figure", () => {
    const data = answer();

    expect(findingValues("lookahead", data, fmt)).toEqual({ leaks: "0", checked: "40" });
    expect(findingValues("low_pbo", data, fmt).pbo).toMatch(/^20\s%$/);
    expect(findingValues("solid_dsr", data, fmt)).toEqual({ dsr: "0,65" });
    expect(findingValues("low_walk_forward", data, fmt)).toEqual({ efficiency: "0,42" });
    expect(findingValues("not_significant", data, fmt)).toEqual({ p: "0,310" });
    expect(findingValues("unlikely_profit", data, fmt).share).toMatch(/^37\s%$/);
    expect(findingValues("recursive_instability", data, fmt)).toMatchObject({ indicator: "RSI(14)" });
  });

  it("says a dash where a figure was not measured", () => {
    const blind = answer({ overfitting: null, deflated: null, bootstrap: null, bias: { leaky: null, checked: 0, leaks: 0, unstable: null, drift: [] } });

    expect(findingValues("high_pbo", blind, fmt)).toEqual({ pbo: "—" });
    expect(findingValues("low_dsr", blind, fmt)).toEqual({ dsr: "—" });
    expect(findingValues("unlikely_profit", blind, fmt)).toEqual({ share: "—" });
    expect(findingValues("recursive_instability", blind, fmt)).toEqual({ indicator: "—", drift: "—" });
  });

  it("scores each control from 0 to 100, and leaves out what was not measured", () => {
    const data = answer();

    expect(COMPONENTS.map((c) => componentScore(data, c))).toEqual([80, 65, null, null, 0]);
  });

  it("counts the neighbours without the strategy, and a search's trials as declared", () => {
    expect(comparedWith(answer())).toBe(15);
    expect(comparedWith(answer({ trials: "search", deflated: { dsr: 0.2, sharpe: 0.01, threshold: 0.05, trials: 3000, sampled: 300 } }))).toBe(3000);
    expect(comparedWith(answer({ overfitting: null }))).toBeNull();
  });
});

describe("the null of a permutation test", () => {
  const permutation = (fields: Partial<Permutation>): Permutation => ({ observed: 1.2, p_value: 0.25, permutations: 7, untraded: 1, percentile: 5 / 7, rivals: 0, null: [-0.4, 0, 0.3, 0.8, 1.2, 1.6], ...fields });

  it("draws the shuffles that traded and marks the strategy inside their range", () => {
    const found = nullView(permutation({}));

    expect(found).not.toBeNull();
    expect(found?.bins.reduce((total, bin) => total + bin.count, 0)).toBe(6); // the untraded one is not drawn
    expect(found?.beaten).toBe(5); // of its 7 shuffles
    expect(found?.observed).toBe(1.2);
    const high = permutation({ observed: 2.5, percentile: 1 });
    expect(nullView(high)?.bins.at(-1)?.upper).toBeCloseTo(2.5);
  });

  it("has nothing to draw without a ratio, a traded shuffle or a null kept with the result", () => {
    expect(nullView(permutation({ observed: null, percentile: null }))).toBeNull();
    expect(nullView(permutation({ null: [] }))).toBeNull();
    expect(nullView(permutation({ percentile: undefined, null: undefined }))).toBeNull();
  });
});
