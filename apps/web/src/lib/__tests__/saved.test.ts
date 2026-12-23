import { describe, expect, it } from "vitest";

import { INCUBATION_DEFAULTS } from "@/lib/util/incubation";
import {
  canIncubate,
  filterSaved,
  incubationOf,
  marketOf,
  savedKey,
  savedMarkets,
  standingCounts,
  type SavedStrategy,
} from "@/lib/util/saved";

const STRATEGY: SavedStrategy["strategy"] = {
  entry: { conditions: [] },
  exit: { conditions: [] },
} as unknown as SavedStrategy["strategy"];

function saved(symbol: string, frequency: string, standing: SavedStrategy["standing"], rank = 0): SavedStrategy {
  return {
    search_id: `search-${symbol}-${frequency}`,
    recorded_at: "2026-12-20T03:00:00Z",
    symbol,
    frequency,
    holdout_start: "2026-01-01",
    end: "2026-12-19",
    rank,
    strategy: STRATEGY,
    definition_hash: `${rank}`.padStart(12, "a"),
    standing,
    fitness: 0.4,
    score: 70,
    holdout_sharpe: standing === "validated" ? 1.1 : null,
    holdout_return: standing === "validated" ? 0.05 : 0,
    holdout_trades: standing === "validated" ? 6 : 0,
  };
}

const BEST = saved("SYN/USDT", "4h", "validated");
const SECOND = saved("SYN/USDT", "4h", "candidate", 1);
const DAILY = saved("SYN.MC", "1d", "candidate");
const WEEKLY = saved("SYN/USDT", "1w", "validated");
const LISTED = [BEST, SECOND, DAILY, WEEKLY, saved("SYN/USDT", "4h", "validated", 2)];

describe("saved strategies", () => {
  it("names a market by its symbol and its bars, in the order they first appear", () => {
    expect(marketOf(BEST)).toBe("SYN/USDT · 4h");
    expect(savedMarkets(LISTED)).toEqual(["SYN/USDT · 4h", "SYN.MC · 1d", "SYN/USDT · 1w"]);
    expect(savedMarkets([])).toEqual([]);
  });

  it("filters by standing and market, keeping the registry's order", () => {
    expect(filterSaved(LISTED, "all", null)).toEqual(LISTED);
    expect(filterSaved(LISTED, "validated", null).map((s) => s.frequency)).toEqual(["4h", "1w", "4h"]);
    expect(filterSaved(LISTED, "candidate", "SYN/USDT · 4h").map((s) => s.rank)).toEqual([1]);
    expect(filterSaved(LISTED, "validated", "SYN.MC · 1d")).toEqual([]);
  });

  it("counts each standing within the market shown", () => {
    expect(standingCounts(LISTED, null)).toEqual({ all: 5, validated: 3, candidate: 2 });
    expect(standingCounts(LISTED, "SYN/USDT · 4h")).toEqual({ all: 3, validated: 2, candidate: 1 });
    expect(standingCounts([], null)).toEqual({ all: 0, validated: 0, candidate: 0 });
  });

  it("incubates only bars of a day or less, with the costs of where it trades", () => {
    expect(canIncubate(BEST)).toBe(true);
    expect(canIncubate(WEEKLY)).toBe(false);
    expect(incubationOf(WEEKLY)).toBeNull();
    expect(incubationOf(DAILY)).toEqual({
      symbol: "SYN.MC",
      strategy: STRATEGY,
      frequency: "1d",
      profile: null,
      commission_bps: null,
      initial_capital: INCUBATION_DEFAULTS.initialCapital,
    });
  });

  it("keys a strategy by its search and its definition", () => {
    expect(savedKey(SECOND)).toBe("search-SYN/USDT-4h/aaaaaaaaaaa1");
  });
});
