import { describe, expect, it } from "vitest";

import {
  combineText,
  conditionText,
  dossierHref,
  dossierOf,
  holdoutRows,
  STRETCHES,
  strategyRules,
  stretchLines,
  type Dossier,
  type DossierPeriod,
} from "@/lib/util/dossier";

const SEARCH = "0b7d3c3e-2f7a-4f0e-9f6c-6a1d2a3b4c5d";
const HASH = "abcabcabcabc";

describe("the dossier's address", () => {
  it("names the search and the hash, and reads them back", () => {
    const href = dossierHref({ search_id: SEARCH, definition_hash: HASH });

    expect(href).toBe(`/laboratory/dossier?search=${SEARCH}&hash=${HASH}`);
    const query = new URLSearchParams(href.split("?")[1]);
    expect(dossierOf(query.get("search"), query.get("hash"))).toEqual({ search: SEARCH, hash: HASH });
  });

  it("names nothing that cannot exist", () => {
    expect(dossierOf(null, HASH)).toBeNull();
    expect(dossierOf(SEARCH, null)).toBeNull();
    expect(dossierOf("not-a-uuid", HASH)).toBeNull();
    expect(dossierOf(SEARCH, "ABCABCABCABC")).toBeNull();
    expect(dossierOf(SEARCH, "abcabc")).toBeNull();
  });
});

describe("a strategy's rules", () => {
  it("reads each kind of condition in one notation for both languages", () => {
    expect(conditionText({ type: "threshold", indicator: "RSI", params: { window: 14 }, op: "lt", threshold: 30 })).toBe("RSI(window=14) < 30");
    expect(conditionText({ type: "slope", indicator: "SMA", params: { window: 3 }, op: "rising", bars: 1 })).toBe("SMA(window=3) ↑1");
    expect(conditionText({ type: "slope", indicator: "PRICE", op: "falling", bars: 2, negate: true })).toBe("NOT PRICE ↓2");
    expect(
      conditionText({ type: "cross", a: { indicator: "EMA", params: { window: 9 } }, b: { indicator: "EMA", params: { window: 21 } }, op: "cross_above" }),
    ).toBe("EMA(window=9) ⤴ EMA(window=21)");
    expect(conditionText({ type: "compare", a: { indicator: "PRICE" }, b: { indicator: "SMA", params: { window: 200 } }, op: "below" })).toBe("PRICE < SMA(window=200)");
    expect(conditionText({ type: "pattern", pattern: "engulfing", params: { body: 1, wick: 2 }, lookback: 3 })).toBe("engulfing(body=1, wick=2) @3");
    expect(conditionText({ type: "pattern", pattern: "hammer" })).toBe("hammer");
  });

  it("sorts an indicator's parameters, so one definition always reads the same", () => {
    expect(conditionText({ type: "threshold", indicator: "MACD", params: { slow: 26, fast: 12 }, op: "gt", threshold: 0 })).toBe("MACD(fast=12, slow=26) > 0");
  });

  it("says how a block joins its conditions", () => {
    const conditions = [
      { type: "slope", indicator: "PRICE", op: "rising", bars: 1 },
      { type: "slope", indicator: "PRICE", op: "rising", bars: 2 },
      { type: "slope", indicator: "PRICE", op: "rising", bars: 3 },
    ] as const;
    expect(combineText({ conditions: [...conditions] })).toBe("AND");
    expect(combineText({ combine: "OR", conditions: [...conditions] })).toBe("OR");
    expect(combineText({ combine: "K_OF_N", k: 2, conditions: [...conditions] })).toBe("2/3");
  });

  it("lists the blocks a strategy has, the short ones only when it shorts", () => {
    const rising = { type: "slope", indicator: "PRICE", op: "rising", bars: 1 } as const;
    const falling = { type: "slope", indicator: "PRICE", op: "falling", bars: 1 } as const;
    const long = strategyRules({ entry: { conditions: [rising] }, exit: { conditions: [falling] } });
    const both = strategyRules({
      entry: { conditions: [rising] },
      exit: { conditions: [falling] },
      direction: "both",
      short_entry: { conditions: [falling] },
      short_exit: { conditions: [rising] },
    });

    expect(long.map((block) => block.side)).toEqual(["entry", "exit"]);
    expect(long[0]).toEqual({ side: "entry", combine: "AND", conditions: ["PRICE ↑1"] });
    expect(both.map((block) => block.side)).toEqual(["entry", "exit", "shortEntry", "shortExit"]);
  });
});

const PERIODS: Pick<DossierPeriod, "stretch" | "start" | "end">[] = [
  { stretch: "search", start: "2026-01-01", end: "2026-01-03" },
  { stretch: "holdout", start: "2026-01-04", end: "2026-01-05" },
  { stretch: "since", start: "2026-01-06", end: "2026-01-06" },
];
const EQUITY = ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05", "2026-01-06"].map((time, index) => ({ time, value: 100 + index }));

describe("the curve's stretches", () => {
  it("splits every bar into its stretch, each joined to the one before", () => {
    const lines = stretchLines(EQUITY, PERIODS);

    expect(lines.map((line) => line.stretch)).toEqual([...STRETCHES]);
    expect(lines.map((line) => line.points.map((point) => point.time))).toEqual([
      ["2026-01-01", "2026-01-02", "2026-01-03"],
      ["2026-01-03", "2026-01-04", "2026-01-05"],
      ["2026-01-05", "2026-01-06"],
    ]);
  });

  it("draws nothing for a stretch without bars on the curve", () => {
    const lines = stretchLines(EQUITY.slice(0, 3), PERIODS);

    expect(lines.map((line) => line.stretch)).toEqual(["search"]);
  });
});

function dossier(periodTrades: number, sharpe: number | null, total: number): Pick<Dossier, "strategy" | "periods"> {
  return {
    strategy: { holdout_trades: 7, holdout_sharpe: 1.2, holdout_return: 0.081 } as Dossier["strategy"],
    periods: [{ stretch: "holdout", start: "2026-01-04", end: "2026-01-05", bars: 2, trades: periodTrades, total_return: total, buy_and_hold: 0, sharpe, max_drawdown: null, psr: null, bars_needed: null }],
  };
}

describe("the holdout, kept and measured again", () => {
  it("is the same figure by figure up to the machine's rounding", () => {
    const rows = holdoutRows(dossier(7, 1.2 + 1e-12, 0.081));

    expect(rows.map((row) => row.figure)).toEqual(["trades", "sharpe", "return"]);
    expect(rows.every((row) => row.same)).toBe(true);
  });

  it("says which figure moved", () => {
    const rows = holdoutRows(dossier(8, null, 0.07));
    const [trades, sharpe, total] = rows;

    expect(trades).toEqual({ figure: "trades", kept: 7, measured: 8, same: false });
    expect(sharpe).toEqual({ figure: "sharpe", kept: 1.2, measured: null, same: false });
    expect(total?.same).toBe(false);
  });

  it("is never the same without a holdout measured", () => {
    const rows = holdoutRows({ strategy: dossier(7, 1.2, 0.081).strategy, periods: [] });

    expect(rows.every((row) => !row.same && row.measured === null)).toBe(true);
  });
});
