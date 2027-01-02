import { describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/api/client";
import { formatter } from "@/lib/i18n/format";
import {
  amountText,
  CHART_GROUPS,
  CHARTS,
  chartIsMultiple,
  chartLines,
  lastPeriod,
  newestFirst,
  RATIO_GROUPS,
  ratioText,
  STATEMENTS,
  statementRows,
  type FiscalPeriod,
  type Fundamentals,
  type RatioKey,
} from "@/lib/util/fundamentals";

const fmt = formatter("en");

const RATIO_KEYS: RatioKey[] = [
  "gross_margin",
  "operating_margin",
  "net_margin",
  "roe",
  "roa",
  "asset_turnover",
  "equity_multiplier",
  "debt_to_equity",
  "net_debt_to_ebitda",
  "interest_coverage",
  "current_ratio",
  "effective_tax_rate",
  "free_cash_flow_margin",
  "cash_conversion",
  "payout",
  "earnings_per_share",
  "revenue_growth",
  "net_income_growth",
  "eps_growth",
];

function ratios(values: Partial<Schemas["RatiosOut"]>): Schemas["RatiosOut"] {
  return { ...Object.fromEntries(RATIO_KEYS.map((key) => [key, null])), ...values } as Schemas["RatiosOut"];
}

/** SYNTHETIC accounts: two years, the last one dated by the legal deadline. */
function period(end: string, published: string, publication: FiscalPeriod["publication"], figures: FiscalPeriod["figures"], values: Partial<Schemas["RatiosOut"]>): FiscalPeriod {
  return { end, published, publication, figures, ratios: ratios(values) };
}

const SYNTHETIC: Fundamentals = {
  symbol: "SYN.MC",
  currency: "EUR",
  period: "annual",
  source: { provider: "synthetic", retrieved_at: "2026-01-01T00:00:00Z", dataset: "unit-tests" },
  known_on: null,
  split_adjusted: false,
  items: ["net_income", "revenue", "total_equity", "dividends_paid"],
  periods: [
    period("2022-12-31", "2023-02-24", "filed", { revenue: 100, net_income: 10, total_equity: 50, dividends_paid: -4 }, { net_margin: 0.1, roe: null }),
    period("2023-12-31", "2024-04-29", "deadline", { revenue: 110, net_income: 12.1, total_equity: 60, dividends_paid: null }, { net_margin: 0.11, roe: 0.22, revenue_growth: 0.1 }),
  ],
};

describe("the catalogues", () => {
  it("place every ratio in exactly one family, with the key of its note", () => {
    const placed = RATIO_GROUPS.flatMap((group) => group.ratios);
    expect([...placed].sort()).toEqual([...RATIO_KEYS].sort());
    expect(RATIO_GROUPS.map((group) => group.note)).toEqual(["margins", "returns_on_capital", "leverage", "cash_and_liquidity", "earnings_per_share", "fundamental_growth"]);
  });

  it("place every figure in exactly one statement", () => {
    const items = STATEMENTS.flatMap((group) => group.items);
    expect(new Set(items).size).toBe(items.length);
    expect(items).toHaveLength(22);
  });

  it("draw one unit per chart: never a multiple on the scale of a percentage", () => {
    expect(CHART_GROUPS.filter(chartIsMultiple)).toEqual(["leverage"]);
    for (const group of CHART_GROUPS) {
      const multiples = CHARTS[group].map((key) => ratioText(key, 1, fmt, "EUR").endsWith("×"));
      expect(new Set(multiples).size).toBe(1);
    }
  });
});

describe("ratioText", () => {
  it("writes shares as percentages, changes with their sign, multiples as times and EPS as money", () => {
    expect(ratioText("net_margin", 0.105, fmt, "EUR")).toBe("10.5%");
    expect(ratioText("revenue_growth", 0.1, fmt, "EUR")).toBe("+10.0%");
    expect(ratioText("eps_growth", -0.25, fmt, "EUR")).toBe("-25.0%");
    expect(ratioText("net_debt_to_ebitda", 2, fmt, "EUR")).toBe("2.00×");
    expect(ratioText("earnings_per_share", 1.05, fmt, "EUR")).toContain("1.05");
  });

  it("never prints what is undefined", () => {
    expect(ratioText("roe", null, fmt, "EUR")).toBe("—");
    expect(ratioText("roe", Number.NaN, fmt, "EUR")).toBe("—");
    expect(amountText(undefined, fmt)).toBe("—");
    expect(amountText(12_900_000_000, fmt)).toBe(fmt.compact(12_900_000_000));
  });
});

describe("the periods", () => {
  it("are shown newest first, without reordering what the API sent", () => {
    expect(newestFirst(SYNTHETIC.periods).map((p) => p.end)).toEqual(["2023-12-31", "2022-12-31"]);
    expect(SYNTHETIC.periods[0]?.end).toBe("2022-12-31");
    expect(lastPeriod(SYNTHETIC)?.publication).toBe("deadline");
    expect(lastPeriod({ ...SYNTHETIC, periods: [] })).toBeNull();
  });
});

describe("statementRows", () => {
  it("groups what the issuer reported by statement, in the analyst's order, a value per period", () => {
    const groups = statementRows(SYNTHETIC, newestFirst(SYNTHETIC.periods));
    expect(groups.map((group) => group.statement)).toEqual(["income", "balance", "cash_flow"]);
    expect(groups[0]?.rows).toEqual([
      { item: "revenue", values: [110, 100] },
      { item: "net_income", values: [12.1, 10] },
    ]);
    // Not reported that year: a gap, never a zero.
    expect(groups[2]?.rows).toEqual([{ item: "dividends_paid", values: [null, -4] }]);
  });
});

describe("chartLines", () => {
  it("draws the ratios of the chart oldest first, with gaps where undefined", () => {
    const lines = chartLines(SYNTHETIC, "returns");
    // ROA is undefined in every year: not drawn; ROE keeps the colour of its place.
    expect(lines).toEqual([
      {
        key: "roe",
        slot: 0,
        points: [
          { time: "2022-12-31", value: null },
          { time: "2023-12-31", value: 0.22 },
        ],
      },
    ]);
    expect(chartLines(SYNTHETIC, "margins").map((line) => [line.key, line.slot])).toEqual([["net_margin", 2]]);
    expect(chartLines(SYNTHETIC, "leverage")).toEqual([]);
  });
});
