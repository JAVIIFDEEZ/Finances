import { describe, expect, it } from "vitest";

import { compareRequest, correctedAway, diversifyingPair, letterOf, pairLabel, pairVerdict, type Comparison, type StrategyPair } from "@/lib/util/comparison";

const FORM = { symbol: " san.mc ", strategies: ["sma_crossover", "ema_trend", "", ""] as const, start: "", end: "2024-12-31", profile: "", commission: "", initialCapital: 10_000 };

function pair(first: number, second: number, extra: Partial<StrategyPair> = {}): StrategyPair {
  return {
    first,
    second,
    correlation: 0.5,
    difference: { point: 1, low: 0.2, high: 1.8, confidence: 0.95, standard_error: 0.4, p_value: 0.01, observations: 250, lags: 4 },
    adjusted_p: 0.03,
    significant: true,
    better: first,
    ...extra,
  };
}

describe("compareRequest", () => {
  it("sends the strategies chosen, in their order, and leaves the empty figures to the profile", () => {
    expect(compareRequest({ ...FORM, strategies: [...FORM.strategies] })).toEqual({
      symbol: "SAN.MC",
      strategies: ["sma_crossover", "ema_trend"],
      start: null,
      end: "2024-12-31",
      profile: null,
      commission_bps: null,
      initial_capital: 10_000,
    });
  });

  it("asks each strategy once and nothing with fewer than two different ones", () => {
    expect(compareRequest({ ...FORM, strategies: ["sma_crossover", "ema_trend", "sma_crossover", ""] })?.strategies).toEqual(["sma_crossover", "ema_trend"]);
    expect(compareRequest({ ...FORM, strategies: ["sma_crossover", "sma_crossover", "", ""] })).toBeNull();
    expect(compareRequest({ ...FORM, strategies: ["", "", "", ""] })).toBeNull();
  });

  it("keeps your commission only when it is a number", () => {
    expect(compareRequest({ ...FORM, strategies: [...FORM.strategies], commission: "2.5" })?.commission_bps).toBe(2.5);
    expect(compareRequest({ ...FORM, strategies: [...FORM.strategies], commission: "abc" })?.commission_bps).toBeNull();
  });
});

describe("a pair", () => {
  it("is named by its letters, as its difference reads", () => {
    expect(letterOf(0)).toBe("A");
    expect(letterOf(3)).toBe("D");
    expect(letterOf(4)).toBe("5");
    expect(pairLabel({ first: 0, second: 2 })).toBe("A − C");
  });

  it("says which one is better beyond noise, neither, or that it was not measured", () => {
    expect(pairVerdict(pair(0, 1))).toBe("first");
    expect(pairVerdict(pair(0, 1, { better: 1 }))).toBe("second");
    expect(pairVerdict(pair(0, 1, { better: null, significant: false }))).toBe("tie");
    expect(pairVerdict(pair(0, 1, { difference: null, adjusted_p: null, significant: false, better: null }))).toBe("untested");
  });
});

describe("correctedAway", () => {
  it("finds the pairs an interval alone would separate and the correction keeps together", () => {
    const alone = pair(1, 2, { adjusted_p: 0.08, significant: false, better: null });
    const below = pair(0, 1, { difference: { point: -1, low: -1.8, high: -0.2, confidence: 0.95, standard_error: 0.4, p_value: 0.02, observations: 250, lags: 4 }, adjusted_p: 0.07, significant: false, better: null });
    const noise = pair(0, 2, { difference: { point: 0.3, low: -0.5, high: 1.1, confidence: 0.95, standard_error: 0.4, p_value: 0.4, observations: 250, lags: 4 }, adjusted_p: 0.4, significant: false, better: null });
    const kept = pair(0, 3);
    const unmeasured = pair(2, 3, { difference: null, adjusted_p: null, significant: false, better: null });

    expect(correctedAway([alone, below, noise, kept, unmeasured])).toEqual([alone, below]);
  });
});

describe("a comparison", () => {
  const data: Pick<Comparison, "pairs" | "most_diversifying"> = {
    pairs: [pair(0, 1), pair(0, 2, { better: 2 }), pair(1, 2, { better: null, significant: false, correlation: 0.1 })],
    most_diversifying: 2,
  };

  it("names the pair the API found least correlated, or none", () => {
    expect(diversifyingPair(data)?.correlation).toBe(0.1);
    expect(diversifyingPair({ ...data, most_diversifying: null })).toBeNull();
  });
});
