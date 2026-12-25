import { describe, expect, it } from "vitest";

import { coverageGap, edgeOverBaseline, isDecided, setsAlwaysBoth, verdictTone } from "@/lib/util/direction";

const conformal = {
  alpha: 0.1,
  calibration: 60,
  min_probability: 0.42,
  degenerate: false,
  holdout: { observations: 60, covered: 0.85, both: 0.6, empty: 0, mean_size: 1.6 },
  adaptive_observations: 60,
  adaptive_error: 0.1,
};

describe("direction", () => {
  it("tells a call from an abstention", () => {
    expect(isDecided("up")).toBe(true);
    expect(isDecided("down")).toBe(true);
    expect(isDecided("both")).toBe(false);
    expect(isDecided("neutral")).toBe(false);
    expect(isDecided(null)).toBe(false);
  });

  it("colours a verdict by what it means", () => {
    expect(verdictTone("edge")).toBe("good");
    expect(verdictTone("weak")).toBe("warning");
    expect(verdictTone("no_edge")).toBe("neutral");
  });

  it("measures the hit rate over the majority class, interval included", () => {
    const hit = {
      observations: 200,
      accuracy: 0.56,
      low: 0.49,
      high: 0.62,
      baseline: 0.52,
      up_rate: 0.52,
      significant: false,
      precision_up: 0.57,
      recall_up: 0.6,
      f1_up: 0.58,
    };

    const found = edgeOverBaseline(hit);

    expect(found.edge).toBeCloseTo(0.04);
    expect(found.low).toBeCloseTo(-0.03);
    expect(found.high).toBeCloseTo(0.1);
  });

  it("says how far the sets fall from what they promised", () => {
    expect(coverageGap(conformal)).toBeCloseTo(-0.05);
    expect(coverageGap({ ...conformal, holdout: null })).toBeNull();
    expect(coverageGap({ ...conformal, holdout: { ...conformal.holdout, observations: 0 } })).toBeNull();
    expect(coverageGap(null)).toBeNull();
  });

  it("sees sets that always held both directions, and only those", () => {
    expect(setsAlwaysBoth(conformal)).toBe(false);
    expect(setsAlwaysBoth({ ...conformal, holdout: { ...conformal.holdout, covered: 1, both: 1, mean_size: 2 } })).toBe(true);
    expect(setsAlwaysBoth({ ...conformal, holdout: { observations: 0, covered: 0, both: 0, empty: 0, mean_size: 0 } })).toBe(false);
    expect(setsAlwaysBoth({ ...conformal, holdout: null })).toBe(false);
    expect(setsAlwaysBoth(null)).toBe(false);
  });
});
