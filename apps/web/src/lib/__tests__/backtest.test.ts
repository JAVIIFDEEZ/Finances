import { describe, expect, it } from "vitest";

import { alphaTone, alphaVerdict, backtestRequest, costLines, costShare, excessReturn, yearsBeaten } from "@/lib/util/backtest";

const costs = { commission: 30, tax: 12, slippage: 8, funding: -40, borrow: 0, total: 10 };

describe("backtest", () => {
  it("compares the strategy with holding the instrument", () => {
    expect(excessReturn({ total_return: 0.06, buy_and_hold: -0.27 })).toBeCloseTo(0.33);
  });

  it("weighs the costs against the capital", () => {
    expect(costShare({ costs, initial_capital: 10_000 })).toBeCloseTo(0.001);
    expect(costShare({ costs, initial_capital: 0 })).toBeNull();
  });

  it("lists what was paid or earned, largest first, and leaves out what was not", () => {
    expect(costLines(costs).map((line) => line.kind)).toEqual(["funding", "commission", "tax", "slippage"]);
  });

  it("leaves the optional figures out of the request, so the profile's apply", () => {
    const form = { symbol: " san.mc ", strategy: "sma_crossover" as const, start: "", end: "2026-01-31", profile: "", commission: "", initialCapital: 10_000 };

    expect(backtestRequest(form)).toEqual({
      symbol: "SAN.MC",
      strategy: "sma_crossover",
      start: null,
      end: "2026-01-31",
      profile: null,
      commission_bps: null,
      initial_capital: 10_000,
    });
    expect(backtestRequest({ ...form, commission: "5", profile: "XMAD" })).toMatchObject({ commission_bps: 5, profile: "XMAD" });
    expect(backtestRequest({ ...form, commission: "abc" }).commission_bps).toBeNull();
  });

  it("calls an alpha against holding only beyond chance", () => {
    expect(alphaVerdict(null)).toBe("none");
    expect(alphaVerdict({ alpha: 0.04, alpha_p: 0.01 })).toBe("positive");
    expect(alphaVerdict({ alpha: -0.04, alpha_p: 0.01 })).toBe("negative");
    expect(alphaVerdict({ alpha: 0.2, alpha_p: 0.3 })).toBe("noise");
    expect(alphaVerdict({ alpha: 0.2, alpha_p: null })).toBe("noise"); // nothing to test it with
    expect([alphaTone("positive"), alphaTone("negative"), alphaTone("noise"), alphaTone("none")]).toEqual(["good", "critical", "neutral", "neutral"]);
  });

  it("counts the complete years it beat holding in, never the partial ones", () => {
    const years = [
      { difference: 0.3, partial: true },
      { difference: 0.05, partial: false },
      { difference: -0.02, partial: false },
      { difference: 0, partial: false },
      { difference: 0.1, partial: true },
    ];
    expect(yearsBeaten(years)).toEqual({ beaten: 1, complete: 3 });
    expect(yearsBeaten([])).toEqual({ beaten: 0, complete: 0 });
  });
});
