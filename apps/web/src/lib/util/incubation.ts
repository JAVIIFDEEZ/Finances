/**
 * Incubation (ADR-0074, ADR-0075): what the screens decide from a fixed strategy and its
 * verdict, as pure functions. The API stamps the moment a strategy is fixed and judges it on
 * the bars since; these say what to ask for, how to colour the verdict and how far each
 * requirement still is.
 */

import type { Schemas } from "@/lib/api/client";
import type { BacktestRequest, ClassicName } from "@/lib/util/backtest";

export type Incubation = Schemas["IncubationOut"];
export type IncubationRequest = Schemas["IncubationIn"];
export type IncubationVerdict = Schemas["IncubationVerdictOut"];
export type IncubationCheck = Schemas["IncubationCheckCode"];
export type IncubationPolicy = Schemas["IncubationPolicyOut"];

/** Methodology notes of the gate and of its statistical evidence. */
export const INCUBATION_NOTES = { gate: "incubation_gate", evidence: "incubation_evidence", family: "incubation_family", promise: "incubation_promise" } as const;

/** The floor of the gate (the API's `IncubationPolicy()`): a policy may only ask more. */
export const FLOOR = { minDays: 14, minTrades: 5, minPsr: 0.95 } as const;
/** Most days the API accepts (`MAX_MIN_DAYS`). */
export const MAX_MIN_DAYS = 3650;
/** Most trades the API accepts (`MAX_MIN_TRADES`). */
export const MAX_MIN_TRADES = 10_000;
/** Daily returns below which the statistical evidence is not measured (`MIN_DAILY_OBSERVATIONS`). */
export const MIN_DAILY_OBSERVATIONS = 14;

/** What the form holds, as typed. */
export interface IncubationForm {
  symbol: string;
  strategy: ClassicName;
  profile: string;
  commission: string;
  initialCapital: number;
  minDays: number;
  minTrades: number;
  minPsr: number;
  requireProfitable: boolean;
}

export const INCUBATION_DEFAULTS: IncubationForm = {
  symbol: "SAN.MC",
  strategy: "sma_crossover",
  profile: "",
  commission: "",
  initialCapital: 10_000,
  minDays: FLOOR.minDays,
  minTrades: FLOOR.minTrades,
  minPsr: FLOOR.minPsr,
  requireProfitable: false,
};

export type FormProblem = "symbol" | "capital" | "commission" | "minDays" | "minTrades" | "minPsr";

/** A commission typed in the form: `null` when left empty, so that the profile's applies. */
function commissionOf(text: string): number | null {
  return text.trim() === "" ? null : Number(text);
}

/** Why the form cannot be sent, as message keys; none when it can. */
export function formProblems(form: IncubationForm): FormProblem[] {
  const problems: FormProblem[] = [];
  const commission = commissionOf(form.commission);
  if (!form.symbol.trim()) problems.push("symbol");
  if (!Number.isFinite(form.initialCapital) || form.initialCapital <= 0) problems.push("capital");
  if (commission !== null && (!Number.isFinite(commission) || commission < 0)) problems.push("commission");
  if (!Number.isFinite(form.minDays) || form.minDays < FLOOR.minDays || form.minDays > MAX_MIN_DAYS) problems.push("minDays");
  if (!Number.isInteger(form.minTrades) || form.minTrades < FLOOR.minTrades || form.minTrades > MAX_MIN_TRADES) problems.push("minTrades");
  if (!Number.isFinite(form.minPsr) || form.minPsr < FLOOR.minPsr || form.minPsr >= 1) problems.push("minPsr");
  return problems;
}

/** The incubation to fix: the symbol as the backtest writes it, and the policy asked for. */
export function incubationRequest(form: IncubationForm): IncubationRequest {
  return {
    symbol: form.symbol.trim().toUpperCase(),
    strategy: form.strategy,
    profile: form.profile || null,
    commission_bps: commissionOf(form.commission),
    initial_capital: form.initialCapital,
    policy: {
      min_days: form.minDays,
      min_trades: form.minTrades,
      min_psr: form.minPsr,
      require_profitable: form.requireProfitable,
    },
  };
}

/** The incubation of a backtest: the same strategy, costs and capital, under the floor. */
export function fromBacktest(request: BacktestRequest): IncubationRequest {
  return {
    symbol: request.symbol,
    strategy: request.strategy,
    profile: request.profile ?? null,
    commission_bps: request.commission_bps ?? null,
    initial_capital: request.initial_capital ?? INCUBATION_DEFAULTS.initialCapital,
  };
}

/** What a verdict says: it has incubated, it decayed for good, or it is still incubating. */
export type VerdictState = "incubated" | "decayed" | "incubating";

export function verdictState(verdict: Pick<IncubationVerdict, "incubated" | "missing">): VerdictState {
  if (verdict.incubated) return "incubated";
  return verdict.missing.includes("not_decayed") ? "decayed" : "incubating";
}

/** Colour of the verdict: a state, so a status colour, with incubating as work in progress. */
export function verdictTone(state: VerdictState): "good" | "critical" | "accent" {
  if (state === "incubated") return "good";
  if (state === "decayed") return "critical";
  return "accent";
}

/** Whether no bar has opened since the strategy was fixed: its record has not started. */
export function notStarted(verdict: Pick<IncubationVerdict, "statistical">): boolean {
  return verdict.statistical.observations === 0;
}

/**
 * Whether, at the Sharpe ratio observed, no track record would reach the PSR asked for: it
 * shows no excess over the benchmark (measured, so not for lack of returns).
 */
export function neverReaches(evidence: Pick<IncubationVerdict["statistical"], "short" | "passes" | "min_track_record">): boolean {
  return !evidence.short && !evidence.passes && evidence.min_track_record === null;
}

/** What is still missing, in the order the gate tells it, with how far each is. */
export type Shortfall =
  | { check: "min_days"; days: number }
  | { check: "min_trades"; trades: number }
  | { check: "profitable" }
  | { check: "statistical_edge"; minPsr: number; days: number | null; beyondHorizon: boolean };

/** The requirements a verdict still misses, apart from decay (which nothing can make up). */
export function shortfalls(verdict: Pick<IncubationVerdict, "missing" | "days_remaining" | "trades_remaining" | "statistical">): Shortfall[] {
  const parts: Shortfall[] = [];
  for (const check of verdict.missing) {
    if (check === "min_days") parts.push({ check, days: verdict.days_remaining });
    else if (check === "min_trades") parts.push({ check, trades: verdict.trades_remaining });
    else if (check === "profitable") parts.push({ check });
    else if (check === "statistical_edge") {
      const evidence = verdict.statistical;
      parts.push({ check, minPsr: evidence.required_psr, days: evidence.days_remaining, beyondHorizon: evidence.beyond_horizon });
    }
  }
  return parts;
}

/** Whether a requirement is met, in the verdict's order; absent from it, `null`. */
export function isMet(verdict: Pick<IncubationVerdict, "checks">, check: IncubationCheck): boolean | null {
  return verdict.checks.find((item) => item.check === check)?.met ?? null;
}

export type IncubationPromise = Schemas["IncubationPromiseOut"];

/**
 * What its record says of the backtest that chose it (ADR-0095): `below` it beyond noise,
 * `above` the band it would fall in had it kept the backtest's Sharpe, `within` that band,
 * or `none` with nothing to compare yet.
 */
export function promiseState(promise: Pick<IncubationPromise, "below" | "forward_sharpe" | "high"> | null | undefined): "none" | "below" | "within" | "above" {
  if (!promise) return "none";
  if (promise.below) return "below";
  return promise.forward_sharpe > promise.high ? "above" : "within";
}

/** The tone of that state: below its backtest is a warning, not a failure (it is not gated). */
export function promiseTone(state: ReturnType<typeof promiseState>): "neutral" | "good" | "warning" {
  if (state === "below") return "warning";
  if (state === "above") return "good";
  return "neutral";
}
