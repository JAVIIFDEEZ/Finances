/**
 * Comparing strategies (ADR-0080): what the screen decides from a comparison, as pure functions.
 */

import type { Schemas } from "@/lib/api/client";
import type { ClassicName } from "@/lib/util/backtest";

export type Comparison = Schemas["StrategyComparisonOut"];
export type CompareRequest = Schemas["CompareStrategiesIn"];
export type ComparedStrategy = Comparison["strategies"][number];
export type StrategyPair = Comparison["pairs"][number];

/** The letters that name the strategies of a comparison, in the order asked. */
export const LETTERS = ["A", "B", "C", "D"] as const;

/** What one pair says. */
export type PairVerdict = "first" | "second" | "tie" | "untested";

/**
 * The request of a form: the strategies chosen, each once and in their order (an empty slot is
 * left out), and the optional figures left out when empty, so the profile's apply. ``null``
 * with fewer than two different strategies: there is nothing to compare.
 */
export function compareRequest(form: {
  symbol: string;
  strategies: readonly (ClassicName | "")[];
  start: string;
  end: string;
  profile: string;
  commission: string;
  initialCapital: number;
}): CompareRequest | null {
  const chosen = [...new Set(form.strategies.filter((name): name is ClassicName => name !== ""))];
  if (chosen.length < 2) return null;
  const commission = form.commission.trim() === "" ? null : Number(form.commission);
  return {
    symbol: form.symbol.trim().toUpperCase(),
    strategies: chosen,
    start: form.start || null,
    end: form.end || null,
    profile: form.profile || null,
    commission_bps: commission !== null && Number.isFinite(commission) ? commission : null,
    initial_capital: form.initialCapital,
  };
}

/** Which of the two is better beyond noise, neither, or that the difference was not measured. */
export function pairVerdict(pair: StrategyPair): PairVerdict {
  if (pair.difference == null) return "untested";
  if (pair.better === pair.first) return "first";
  if (pair.better === pair.second) return "second";
  return "tie";
}

/**
 * The pairs whose interval alone leaves zero out but that the correction keeps together: what
 * comparing several pairs at once costs. A desk that read each interval on its own would have
 * declared these a winner.
 */
export function correctedAway(pairs: readonly StrategyPair[]): StrategyPair[] {
  return pairs.filter((pair) => {
    const difference = pair.difference;
    return difference != null && (difference.low > 0 || difference.high < 0) && !pair.significant;
  });
}

/** The pair whose returns move together least (the API's choice), or ``null``. */
export function diversifyingPair(data: Pick<Comparison, "pairs" | "most_diversifying">): StrategyPair | null {
  return data.most_diversifying == null ? null : (data.pairs[data.most_diversifying] ?? null);
}

/** The letter of the strategy at a position (A, B…), as the screen names it. */
export function letterOf(index: number): string {
  return LETTERS[index] ?? String(index + 1);
}

/** A pair as its difference reads: the first's Sharpe ratio less the second's (``A − B``). */
export function pairLabel(pair: Pick<StrategyPair, "first" | "second">): string {
  return `${letterOf(pair.first)} − ${letterOf(pair.second)}`;
}
