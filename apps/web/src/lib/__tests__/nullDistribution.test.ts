import { describe, expect, it } from "vitest";

import { binCount, nullBins, percentileRank, quantile } from "@/lib/util/nullDistribution";

describe("null distribution", () => {
  it("rounds a percentile down, so that one a shuffle beat never reads as 100", () => {
    expect(percentileRank(1 - 1 / 250)).toBe(99);
    expect(percentileRank(1)).toBe(100);
    expect(percentileRank(0.97)).toBe(97); // 96.99999… in floating point
    expect(percentileRank(0)).toBe(0);
  });

  it("gives a null about the square root of its shuffles in bins, from 8 to 30", () => {
    expect([binCount(4), binCount(199), binCount(250), binCount(5000)]).toEqual([8, 14, 16, 30]);
  });

  it("bins every shuffle and spans the strategy's own ratio", () => {
    const values = [-1, -0.5, 0, 0.2, 0.4, 0.5, 1];

    const bins = nullBins(values, 3, 8);

    expect(bins).toHaveLength(8);
    expect(bins[0]?.lower).toBe(-1);
    expect(bins.at(-1)?.upper).toBe(3); // the strategy beat them all: it widens the chart
    expect(bins.reduce((sum, bin) => sum + bin.count, 0)).toBe(values.length);
    expect(bins.map((bin) => bin.count)).toEqual([1, 1, 3, 1, 1, 0, 0, 0]); // bins of 0.5 from -1
  });

  it("puts the highest shuffle in the last bin, and has nothing to bin without shuffles", () => {
    expect(nullBins([0, 1], null, 8).at(-1)?.count).toBe(1);
    expect(nullBins([], 1.2)).toEqual([]);
    expect(nullBins([0.3, 0.3], 0.3)).toEqual([{ lower: -0.2, upper: 0.8, count: 2 }]);
  });

  it("reads the quantiles of the null as NumPy does", () => {
    const sorted = [0, 1, 2, 3, 4];

    expect([quantile(sorted, 0.5), quantile(sorted, 0.95), quantile([2], 0.95)]).toEqual([2, 3.8, 2]);
    expect(quantile([], 0.5)).toBeNull();
  });
});
