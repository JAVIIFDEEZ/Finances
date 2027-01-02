import { describe, expect, it } from "vitest";

import { axisParts, axisValue, sharpeBins, spaceTone, spaceVerdict, type ParameterSpace } from "@/lib/util/parameterSpace";

function space(overrides: Partial<ParameterSpace> = {}): ParameterSpace {
  return {
    definition_hash: "abc",
    axes: [{ name: "risk.stop_loss_pct", low: 0.01, high: 0.1, integer: false, value: 0.05, values: [0.01, 0.1], best: 0.1 }],
    size: 2,
    truncated: false,
    combos: [
      { values: [0.01], sharpe: 0.2 },
      { values: [0.1], sharpe: 0.6 },
    ],
    refused: 0,
    untraded: 0,
    observed: 0.5,
    observed_gap: 0.1,
    observed_percentile: 0.5,
    spread: { median: 0.4, p25: 0.3, p5: 0.22, positive_share: 1, best: 0.6, gap: 0.2, optimism: 1 / 3 },
    ...overrides,
  };
}

describe("what a parameter space says", () => {
  it("reads its median's sign, and says when it is empty or unmeasured", () => {
    expect([spaceVerdict(space()), spaceTone(space())]).toEqual(["positive", "good"]);
    const losing = space({ spread: { median: -0.1, p25: -0.2, p5: -0.3, positive_share: 0.2, best: 0.1, gap: 0.2, optimism: 2 } });
    expect([spaceVerdict(losing), spaceTone(losing)]).toEqual(["negative", "warning"]);
    expect([spaceVerdict(space({ spread: null })), spaceTone(space({ spread: null }))]).toEqual(["unmeasured", "neutral"]);
    expect(spaceVerdict(space({ axes: [], spread: null }))).toBe("empty");
  });
});

describe("a number's name", () => {
  it("splits into its block, its condition counted from 1, the term of a comparison and the rest", () => {
    expect(axisParts("entry.0.RSI.window")).toEqual({ block: "entry", position: 1, leg: null, rest: "RSI · window" });
    expect(axisParts("short_exit.2.a.EMA.window")).toEqual({ block: "short_exit", position: 3, leg: "a", rest: "EMA · window" });
    expect(axisParts("entry.1.b.SMA.window")).toEqual({ block: "entry", position: 2, leg: "b", rest: "SMA · window" });
    expect(axisParts("entry.0.threshold")).toEqual({ block: "entry", position: 1, leg: null, rest: "threshold" });
    expect(axisParts("risk.stop_loss_pct")).toEqual({ block: "risk", position: null, leg: null, rest: "stop_loss_pct" });
    expect(axisParts("regime.adx_min")).toEqual({ block: "regime", position: null, leg: null, rest: "adx_min" });
    expect(axisParts("odd.name")).toEqual({ block: null, position: null, leg: null, rest: "odd.name" });
  });

  it("writes whole numbers without decimals and nothing as a dash", () => {
    const format = (value: number | null, digits: number) => (value === null ? "—" : value.toFixed(digits));
    expect(axisValue(14, true, format)).toBe("14");
    expect(axisValue(0.05, false, format)).toBe("0.050");
    expect(axisValue(32.5, false, format)).toBe("32.50");
    expect(axisValue(null, false, format)).toBe("—");
  });
});

describe("the histogram of the Sharpe ratios", () => {
  it("puts every measured value in a bin and leaves out the untraded", () => {
    const bins = sharpeBins([-1, -0.5, 0, 0.25, 0.5, 1, null, null]);

    expect(bins).toHaveLength(5); // between 5 and 20, about the square root of 6
    expect(bins.reduce((total, bin) => total + bin.count, 0)).toBe(6);
    expect(bins[0]?.lower).toBe(-1);
    expect(bins.at(-1)?.upper).toBeCloseTo(1);
    expect(bins.at(-1)?.count).toBe(1); // the highest lands in the last bin, closed
  });

  it("widens its range to a marked value without counting it", () => {
    const bins = sharpeBins([0, 0.5, 1, 1.5, 2], [3]);

    expect(bins[0]?.lower).toBe(0);
    expect(bins.at(-1)?.upper).toBeCloseTo(3); // the mark falls inside, not past the last bin
    expect(bins.reduce((total, bin) => total + bin.count, 0)).toBe(5);
    expect(sharpeBins([0.3, 0.3], [Number.NaN])).toEqual([{ lower: 0.25, upper: 0.35, count: 2 }]);
  });

  it("makes one bin of one repeated value and none of nothing", () => {
    expect(sharpeBins([0.3, 0.3, 0.3])).toEqual([{ lower: 0.25, upper: 0.35, count: 3 }]);
    expect(sharpeBins([null, null])).toEqual([]);
  });
});
