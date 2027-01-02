import { describe, expect, it } from "vitest";

import { approvalOf, bandKey, bands, falsePositives, lengths, policyOf, powerFrom, powerRates, withinLimit, type Approval, type Calibration } from "@/lib/util/calibration";

function approval(overrides: Partial<Approval>): Approval {
  return {
    policy: "calibrated",
    preset: "balanced",
    procedure: "best",
    bars: 396,
    truth: "null",
    edge_from: null,
    edge_to: null,
    tested: 100,
    approved: 2,
    rate: 0.02,
    low: 0.006,
    high: 0.07,
    ...overrides,
  };
}

const weights = { pbo: 0.2, dsr: 0.4, walk_forward: 0.2, bootstrap: 0.1, permutation: 0.1 };

/** A calibration with the shape the API serves (the figures are made up for the test). */
const calibration: Calibration = {
  worlds: 10,
  tests: 100,
  limit: 0.05,
  edge_worth_finding: 1,
  policies: [
    { name: "calibrated", weights, robust_from: 72, fragile_from: 40, permutation_alpha: 0.1, pbo_not_robust: 0.5, pbo_overfit: 0.7 },
    { name: "cryptoworld", weights, robust_from: 70, fragile_from: 45, permutation_alpha: 0.1, pbo_not_robust: 0.5, pbo_overfit: 0.7 },
  ],
  approvals: [
    approval({ preset: "thorough", approved: 1, rate: 0.01, low: 0.002, high: 0.05 }),
    approval({ preset: "fast", approved: 9, rate: 0.09, low: 0.05, high: 0.16 }),
    approval({}),
    approval({ truth: "edge", edge_from: 1, edge_to: 1.5, tested: 20, approved: 5, rate: 0.25 }),
    approval({ truth: "edge", edge_from: 3, edge_to: null, tested: 10, approved: 9, rate: 0.9 }),
    approval({ truth: "edge", edge_from: 0.5, edge_to: 1, tested: 10, approved: 0, rate: 0 }),
    approval({ truth: "losing", edge_from: null, edge_to: 0, tested: 30, approved: 0, rate: 0 }),
    approval({ bars: 1188, truth: "edge", edge_from: 1, edge_to: 1.5, tested: 20, approved: 15, rate: 0.75 }),
    approval({ policy: "cryptoworld", approved: 12, rate: 0.12, low: 0.07, high: 0.2 }),
  ],
  truths: [],
};

describe("the bands of true Sharpe ratio", () => {
  it("list the losing strategies first, then the edge from the smallest", () => {
    expect(bands(calibration).map((band) => band.key)).toEqual(["losing", "0.5-1", "1-1.5", "3-"]);
    expect(bandKey({ truth: "edge", edge_from: 3, edge_to: null })).toBe("3-");
  });

  it("read the lengths of the worlds, the shortest first", () => {
    expect(lengths(calibration)).toEqual([396, 1188]);
  });
});

describe("the false positives", () => {
  it("are the null worlds of one policy and length, budget by budget from the cheapest", () => {
    expect(falsePositives(calibration, "calibrated", 396, "best").map((a) => [a.preset, a.approved])).toEqual([
      ["fast", 9],
      ["balanced", 2],
      ["thorough", 1],
    ]);
    expect(falsePositives(calibration, "calibrated", 396, "each")).toEqual([]);
  });

  it("meet the limit only when the whole interval does", () => {
    const [fast, balanced, thorough] = falsePositives(calibration, "calibrated", 396, "best");
    expect([fast, balanced, thorough].map((a) => (a ? withinLimit(a, 0.05) : undefined))).toEqual([false, false, true]);
    expect(withinLimit(approval({ high: null }), 0.05)).toBeNull();
  });
});

describe("the power", () => {
  const where = { policy: "calibrated", bars: 396, preset: "balanced", procedure: "best" } as const;

  it("is given band by band, a gap where nothing was measured", () => {
    expect(powerRates(calibration, where)).toEqual([0, 0, 0.25, 0.9]);
    expect(powerRates(calibration, { ...where, bars: 1188 })).toEqual([null, null, 0.75, null]);
    expect(approvalOf(calibration, { ...where, band: null })?.approved).toBe(2);
  });

  it("pools the bands from an edge on, and has nothing to say without tests", () => {
    expect(powerFrom(calibration, where, 1)).toEqual({ tested: 30, approved: 14, rate: 14 / 30 });
    expect(powerFrom(calibration, { ...where, preset: "fast" }, 1)).toBeNull();
  });

  it("finds each policy by name", () => {
    expect(policyOf(calibration, "cryptoworld")?.robust_from).toBe(70);
  });
});
