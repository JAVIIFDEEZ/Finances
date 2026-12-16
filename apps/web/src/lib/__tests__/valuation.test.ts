import { describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/api/client";
import { formatter } from "@/lib/i18n/format";
import {
  CHART_MULTIPLES,
  cheapness,
  historyPoints,
  isDrawable,
  isYield,
  MULTIPLE_GROUPS,
  multipleText,
  noteOf,
  percentileText,
  reading,
  sessionsWithValue,
  splitText,
  type MultipleKey,
  type Valuation,
} from "@/lib/util/valuation";

const fmt = formatter("en");

const KEYS: MultipleKey[] = [
  "market_cap",
  "enterprise_value",
  "price_to_earnings",
  "earnings_yield",
  "price_to_book",
  "price_to_sales",
  "ev_to_ebitda",
  "ev_to_sales",
  "free_cash_flow_yield",
  "dividend_yield",
  "shareholder_yield",
];

function multiples(values: Partial<Record<MultipleKey, number | null>>): Schemas["MultiplesOut"] {
  return Object.fromEntries(KEYS.map((key) => [key, values[key] ?? null])) as Schemas["MultiplesOut"];
}

function point(day: string, values: Partial<Record<MultipleKey, number | null>>): Schemas["ValuationPointOut"] {
  return { day, close: 10, period_end: "2023-12-31", published: "2024-02-23", publication: "filed", multiples: multiples(values) };
}

const SYNTHETIC: Valuation = {
  symbol: "SYNTH.MC",
  currency: "EUR",
  reporting_currency: "EUR",
  conversion: null,
  shares_per_unit: 1,
  period: "annual",
  years: 5,
  source: { provider: "synthetic", dataset: "unit-tests", retrieved_at: "2026-01-01T00:00:00Z" },
  splits: [],
  latest: point("2025-04-18", { price_to_earnings: 18 }),
  percentiles: multiples({ price_to_earnings: 0.9 }),
  history: [point("2025-04-16", { price_to_earnings: 16 }), point("2025-04-17", { price_to_earnings: null }), point("2025-04-18", { price_to_earnings: 18 })],
};

describe("valuation", () => {
  it("groups every multiple once, with a note", () => {
    const grouped = MULTIPLE_GROUPS.flatMap((group) => group.multiples);
    expect([...grouped].sort()).toEqual([...KEYS].sort());
    for (const key of KEYS) expect(noteOf(key)).toMatch(/^(market_cap_and_ev|valuation_multiples|valuation_yields)$/);
    for (const key of CHART_MULTIPLES) expect(KEYS).toContain(key);
  });

  it("words an amount, a yield and a multiple, and never NaN", () => {
    expect(multipleText("market_cap", 2_500_000_000, fmt, "EUR")).toBe(`${fmt.compact(2_500_000_000)} EUR`);
    expect(multipleText("dividend_yield", 0.031, fmt, "EUR")).toBe(fmt.percent(0.031, 1));
    expect(multipleText("price_to_earnings", 18.04, fmt, "EUR")).toBe("18.0×");
    expect(multipleText("price_to_earnings", Number.NaN, fmt, "EUR")).toBe("—");
    expect(multipleText("price_to_earnings", null, fmt, "EUR")).toBe("—");
  });

  it("reads a percentile as cheap or dear the right way round for a yield", () => {
    expect(percentileText(0.734, fmt)).toBe("73");
    expect(percentileText(null, fmt)).toBe("—");
    expect(isYield("dividend_yield") && !isYield("price_to_book")).toBe(true);
    expect(cheapness("price_to_earnings", 0.1)).toBeCloseTo(0.9);
    expect(cheapness("dividend_yield", 0.9)).toBeCloseTo(0.9);
    expect(cheapness("market_cap", 0.5)).toBeNull(); // a size is not cheap or dear
    expect(reading("price_to_earnings", 0.1)).toBe("cheap");
    expect(reading("price_to_earnings", 0.9)).toBe("dear");
    expect(reading("dividend_yield", 0.9)).toBe("cheap");
    expect(reading("ev_to_ebitda", 0.5)).toBe("middle");
    expect(reading("ev_to_ebitda", Number.NaN)).toBeNull();
  });

  it("draws a gap where a session has no value, and nothing where none has", () => {
    expect(historyPoints(SYNTHETIC, "price_to_earnings")).toEqual([
      { time: "2025-04-16", value: 16 },
      { time: "2025-04-17", value: null },
      { time: "2025-04-18", value: 18 },
    ]);
    expect(isDrawable(SYNTHETIC, "price_to_earnings")).toBe(true);
    expect(isDrawable(SYNTHETIC, "ev_to_ebitda")).toBe(false);
    expect(sessionsWithValue(SYNTHETIC, "price_to_earnings")).toBe(2); // the percentile's N
    expect(sessionsWithValue(SYNTHETIC, "ev_to_ebitda")).toBe(0);
  });

  it("writes a split as it is usually written", () => {
    expect(splitText(4, fmt)).toBe("4:1");
    expect(splitText(0.1, fmt)).toBe("1:10");
    expect(splitText(66 / 65, fmt)).toBe("1.02:1");
    expect(splitText(0, fmt)).toBe("—");
  });
});
