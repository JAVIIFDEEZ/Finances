import { describe, expect, it } from "vitest";

import { checkTone, checksOf, headline, measured, RETESTS, survival, survivalTone, type Retests } from "@/lib/util/retests";

function cascade(overrides: Partial<Retests> = {}): Retests {
  return {
    backtest: {} as Retests["backtest"],
    survived: false,
    checks: [
      { retest: "noise", passed: false },
      { retest: "starting_bar", passed: true },
      { retest: "skipped_trades", passed: null },
      { retest: "parameter_sensitivity", passed: true },
      { retest: "temporal_stability", passed: false },
    ],
    noise: { observed: 1, sharpes: [0.5, null, -0.2], positive: 1 / 3, mean: 0.15, median: 0.15, p5: -0.17, degradation: 0.85, amplitude: 0.1, fraction: 0.25, threshold: 0.6 },
    starting_bar: { starts: [{ offset: 0, sharpe: 1 }, { offset: 5, sharpe: 0.8 }], positive: 1, mean: 0.9, deviation: 0.14, worst: 0.8, threshold: 0.6 },
    skipped: null,
    sensitivity: { observed: 1, sharpes: [0.9, 0.7, -0.1, null], rejected: 1, positive: 0.5, mean: 0.5, deviation: 0.5, p5: -0.06, degradation: 0.3, threshold: 0.5 },
    stability: { profits: [0.1, -0.02, 0.3, 0.01], positive: 3, concentration: 0.73, best: 2, worst: 1, stable: false },
    regimes: null,
    ...overrides,
  };
}

describe("the retest cascade", () => {
  it("never reads a retest that could not measure as passed", () => {
    expect(checkTone(true)).toBe("good");
    expect(checkTone(false)).toBe("critical");
    expect(checkTone(null)).toBe("neutral");
    expect(checkTone(undefined)).toBe("neutral");
  });

  it("says whether the strategy survived, failed one or could not be measured on all", () => {
    expect(survival({ survived: true })).toBe("survived");
    expect(survival({ survived: false })).toBe("failed");
    expect(survival({ survived: null })).toBe("unmeasured");
    expect(survivalTone("survived")).toBe("good");
    expect(survivalTone("failed")).toBe("critical");
    expect(survivalTone("unmeasured")).toBe("warning");
  });

  it("reads each retest's deciding share against its threshold, or nothing when unmeasured", () => {
    const data = cascade();

    expect(headline(data, "noise")).toEqual({ share: 1 / 3, count: 3, threshold: 0.6 });
    expect(headline(data, "starting_bar")).toEqual({ share: 1, count: 2, threshold: 0.6 });
    expect(headline(data, "skipped_trades")).toBeNull();
    expect(headline(data, "parameter_sensitivity")).toEqual({ share: 0.5, count: 4, threshold: 0.5 });
    expect(headline(data, "temporal_stability")).toEqual({ share: 0.75, count: 4, threshold: 0.5 });
    expect(headline(cascade({ stability: null }), "temporal_stability")).toBeNull();
  });

  it("keeps every retest in the cascade's order, unmeasured ones as null", () => {
    const found = checksOf({ checks: [{ retest: "temporal_stability", passed: true }] });

    expect(Object.keys(found)).toEqual([...RETESTS]);
    expect(found.temporal_stability).toBe(true);
    expect(found.noise).toBeNull();
  });

  it("leaves out the runs where the strategy never traded", () => {
    expect(measured([0.5, null, -0.2, Number.NaN])).toEqual([0.5, -0.2]);
  });
});
