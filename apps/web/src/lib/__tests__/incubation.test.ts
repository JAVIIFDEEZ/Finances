import { describe, expect, it } from "vitest";

import { backtestRequest } from "@/lib/util/backtest";
import {
  FLOOR,
  formProblems,
  fromBacktest,
  INCUBATION_DEFAULTS,
  incubationRequest,
  isMet,
  MAX_MIN_DAYS,
  MAX_MIN_TRADES,
  neverReaches,
  notStarted,
  promiseState,
  promiseTone,
  shortfalls,
  verdictState,
  verdictTone,
  type IncubationVerdict,
} from "@/lib/util/incubation";

const policy = { min_days: 14, min_trades: 5, require_profitable: false, min_psr: 0.95, benchmark_sharpe: 0, decay_min_trades: 5, max_drawdown: 0.2, max_loss: 0.1 };

/** A verdict with every requirement met, to be spoiled one at a time. */
function verdict(changes: Partial<IncubationVerdict> = {}): IncubationVerdict {
  return {
    incubation: {
      id: "inc-1",
      symbol: "SAN.MC",
      frequency: "1d",
      strategy: { name: null, entry: [], exit: [] } as unknown as IncubationVerdict["incubation"]["strategy"],
      definition_hash: "0123456789ab",
      name: "sma_crossover",
      profile: null,
      taxable: null,
      commission_bps: null,
      minimum_commission: null,
      slippage_bps: null,
      initial_capital: 10_000,
      policy,
      fixed_at: "2026-11-02T09:30:00Z",
    },
    judged_at: "2026-12-13T09:30:00Z",
    last_bar: "2026-12-12",
    incubated: true,
    checks: [
      { check: "min_days", met: true },
      { check: "min_trades", met: true },
      { check: "not_decayed", met: true },
      { check: "profitable", met: true },
      { check: "statistical_edge", met: true },
    ],
    missing: [],
    days_running: 41,
    trades: 9,
    realized_pnl: 312.5,
    currency: "EUR",
    decayed_at: null,
    days_remaining: 0,
    trades_remaining: 0,
    statistical: {
      passes: true,
      psr: 0.97,
      observations: 30,
      short: false,
      min_psr: 0.95,
      benchmark_sharpe: 0,
      min_track_record: 25,
      days_remaining: 0,
      beyond_horizon: false,
      family: 1,
      required_psr: 0.95,
    },
    ...changes,
  };
}

describe("incubation", () => {
  it("fixes what the form says, the symbol as the backtest writes it, with the policy asked for", () => {
    const asked = incubationRequest({ ...INCUBATION_DEFAULTS, symbol: "  san.mc ", profile: "es_equity", commission: "5", minDays: 30, requireProfitable: true });
    expect(asked).toEqual({
      symbol: "SAN.MC",
      strategy: "sma_crossover",
      profile: "es_equity",
      commission_bps: 5,
      initial_capital: 10_000,
      policy: { min_days: 30, min_trades: 5, min_psr: 0.95, require_profitable: true },
    });
    // An empty commission or profile is left to the profile, not sent as zero.
    expect(incubationRequest(INCUBATION_DEFAULTS)).toMatchObject({ profile: null, commission_bps: null });
  });

  it("never asks less than the floor, nor more than the API accepts", () => {
    expect(formProblems(INCUBATION_DEFAULTS)).toEqual([]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minDays: FLOOR.minDays - 1 })).toEqual(["minDays"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minDays: MAX_MIN_DAYS + 1 })).toEqual(["minDays"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minDays: Number.NaN })).toEqual(["minDays"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minTrades: 4 })).toEqual(["minTrades"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minTrades: 5.5 })).toEqual(["minTrades"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minTrades: MAX_MIN_TRADES + 1 })).toEqual(["minTrades"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minPsr: 0.9 })).toEqual(["minPsr"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minPsr: 1 })).toEqual(["minPsr"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, minDays: 20.5, minTrades: 6, minPsr: 0.99 })).toEqual([]);
  });

  it("says what else stops the form", () => {
    expect(formProblems({ ...INCUBATION_DEFAULTS, symbol: "  " })).toEqual(["symbol"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, initialCapital: 0 })).toEqual(["capital"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, commission: "-1" })).toEqual(["commission"]);
    expect(formProblems({ ...INCUBATION_DEFAULTS, commission: "abc" })).toEqual(["commission"]);
  });

  it("incubates a backtest as it was run, under the floor", () => {
    const form = { symbol: " itx.mc", strategy: "ema_trend" as const, start: "2020-01-01", end: "", profile: "es_equity", commission: "3", initialCapital: 5_000 };
    expect(fromBacktest(backtestRequest(form))).toEqual({ symbol: "ITX.MC", strategy: "ema_trend", profile: "es_equity", commission_bps: 3, initial_capital: 5_000 });
  });

  it("reads the verdict as incubated, decayed for good or still incubating", () => {
    expect(verdictState(verdict())).toBe("incubated");
    expect(verdictState(verdict({ incubated: false, missing: ["min_days", "statistical_edge"] }))).toBe("incubating");
    expect(verdictState(verdict({ incubated: false, missing: ["min_trades", "not_decayed"] }))).toBe("decayed");
    expect(verdictTone("incubated")).toBe("good");
    expect(verdictTone("decayed")).toBe("critical");
    expect(verdictTone("incubating")).toBe("accent");
  });

  it("says how far each missing requirement is, in the gate's order, decay apart", () => {
    const missing = verdict({
      incubated: false,
      missing: ["min_days", "min_trades", "not_decayed", "profitable", "statistical_edge"],
      days_remaining: 6.5,
      trades_remaining: 2,
      statistical: { ...verdict().statistical, passes: false, days_remaining: null, beyond_horizon: true },
    });
    expect(shortfalls(missing)).toEqual([
      { check: "min_days", days: 6.5 },
      { check: "min_trades", trades: 2 },
      { check: "profitable" },
      { check: "statistical_edge", minPsr: 0.95, days: null, beyondHorizon: true },
    ]);
    expect(shortfalls(verdict())).toEqual([]);
  });

  it("asks the PSR raised for the portfolios fixed, not the policy's", () => {
    const among = verdict({
      incubated: false,
      missing: ["statistical_edge"],
      statistical: { ...verdict().statistical, passes: false, family: 4, required_psr: 0.987259, days_remaining: 12 },
    });
    expect(shortfalls(among)).toEqual([{ check: "statistical_edge", minPsr: 0.987259, days: 12, beyondHorizon: false }]);
  });

  it("finds whether a requirement is met, and whether the record has started", () => {
    const spoiled = verdict({ checks: [{ check: "min_days", met: false }] });
    expect(isMet(spoiled, "min_days")).toBe(false);
    expect(isMet(spoiled, "profitable")).toBeNull();
    expect(isMet(verdict(), "profitable")).toBe(true);
    expect(notStarted(verdict())).toBe(false);
    expect(notStarted(verdict({ statistical: { ...verdict().statistical, observations: 0 } }))).toBe(true);
  });

  it("tells a record that never reaches the PSR from one still too short to measure", () => {
    const evidence = verdict().statistical;
    expect(neverReaches(evidence)).toBe(false); // it passes
    expect(neverReaches({ ...evidence, passes: false, min_track_record: null })).toBe(true); // no excess
    expect(neverReaches({ ...evidence, passes: false, min_track_record: null, short: true })).toBe(false); // unmeasured
    expect(neverReaches({ ...evidence, passes: false, min_track_record: 400 })).toBe(false); // on its way
  });

  it("says what its record says of the backtest that chose it", () => {
    const promise = { below: false, forward_sharpe: 0.6, high: 2.4 };
    expect(promiseState(null)).toBe("none");
    expect(promiseState(undefined)).toBe("none"); // a verdict stored before it was measured
    expect(promiseState({ ...promise, below: true, forward_sharpe: -1.2 })).toBe("below");
    expect(promiseState(promise)).toBe("within");
    expect(promiseState({ ...promise, forward_sharpe: 3.1 })).toBe("above");
    expect(["none", "below", "within", "above"].map((state) => promiseTone(state as ReturnType<typeof promiseState>))).toEqual(["neutral", "warning", "neutral", "good"]);
  });
});
