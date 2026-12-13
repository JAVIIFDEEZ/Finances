import { describe, expect, it } from "vitest";

import { familyOf, familySymbol, LABORATORY_DEFAULTS, laboratoryProblems, laboratoryRequest, searchTrials, type SearchFamily } from "@/lib/util/laboratory";

describe("searchTrials", () => {
  it("adds the earlier searches of the market to the search's own trials", () => {
    expect(searchTrials({ tried: 180, prior_tried: 2_000, deflated_by: 2_180 })).toEqual({
      tried: 180,
      prior: 2_000,
      deflatedBy: 2_180,
    });
  });

  it("reads a result kept before the registry as deflated by its own trials", () => {
    expect(searchTrials({ tried: 180 })).toEqual({ tried: 180, prior: 0, deflatedBy: 180 });
  });
});

describe("the family of a market", () => {
  const families: SearchFamily[] = [
    { symbol: "BTC/USDT", frequency: "4h", searches: 1, tried: 70, last: "2026-12-13T01:00:00Z" },
    { symbol: "BTC/USDT", frequency: "1d", searches: 2, tried: 200, last: "2026-12-12T01:00:00Z" },
  ];

  it("is the symbol trimmed and in capitals, at the screen's frequency", () => {
    expect(familySymbol("  btc/usdt ")).toBe("BTC/USDT");
    expect(familyOf(families, " btc/usdt")?.tried).toBe(200);
    expect(familyOf(families, "BTC/USDT", "4h")?.tried).toBe(70);
  });

  it("is none for a market never searched, or another name of it", () => {
    expect(familyOf(families, "BTC-USD")).toBeUndefined();
    expect(familyOf([], "BTC/USDT")).toBeUndefined();
  });
});

describe("the search form", () => {
  it("queues the market as the API counts it, with the seed drawn when left empty", () => {
    const form = { ...LABORATORY_DEFAULTS, symbol: " btc/usdt ", profile: "binance-spot", commission: "7.5" };

    expect(laboratoryRequest(form, () => 0.5)).toEqual({
      symbol: "BTC/USDT",
      preset: "fast",
      direction: "long",
      seed: 2 ** 30,
      profile: "binance-spot",
      commission_bps: 7.5,
      initial_capital: 10_000,
    });
    expect(laboratoryRequest({ ...form, seed: "42", profile: "", commission: "" }, () => 0.5)).toMatchObject({
      seed: 42,
      profile: null,
      commission_bps: null,
    });
  });

  it("says what cannot be sent", () => {
    expect(laboratoryProblems(LABORATORY_DEFAULTS)).toEqual([]);
    expect(laboratoryProblems({ ...LABORATORY_DEFAULTS, symbol: " ", initialCapital: 0, commission: "-1", seed: "1.5" })).toEqual([
      "symbol",
      "capital",
      "commission",
      "seed",
    ]);
    expect(laboratoryProblems({ ...LABORATORY_DEFAULTS, seed: "-3" })).toEqual(["seed"]);
  });
});
