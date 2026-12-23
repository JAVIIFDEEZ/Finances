/**
 * The strategies the Laboratory's searches kept (ADR-0087), as pure functions: which markets
 * they come from, how a listing is filtered and counted, and what an incubation of one asks.
 * Their figures are those of the day each was found; none of this changes them.
 */

import type { Schemas } from "@/lib/api/client";
import { INCUBATION_DEFAULTS, type IncubationRequest } from "@/lib/util/incubation";

export type SavedStrategy = Schemas["SavedStrategyOut"];
export type SavedStanding = SavedStrategy["standing"];
export type StandingFilter = "all" | SavedStanding;
type Frequency = Schemas["Frequency"];

/** The filters of a listing by standing, the widest first. */
export const STANDING_FILTERS = ["all", "validated", "candidate"] as const satisfies readonly StandingFilter[];

/** The rows a listing shows before «see all». */
export const FIRST_SAVED = 10;

/** Bars an incubation can be fixed on: a day or less, because its gate reads a daily equity. */
export const INCUBATION_FREQUENCIES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"] as const satisfies readonly Frequency[];

/** A market as the registry groups searches: its symbol and its bars. */
export function marketOf(strategy: Pick<SavedStrategy, "symbol" | "frequency">): string {
  return `${strategy.symbol} · ${strategy.frequency}`;
}

/** The markets the strategies come from, in the order they first appear (newest search first). */
export function savedMarkets(strategies: readonly Pick<SavedStrategy, "symbol" | "frequency">[]): string[] {
  return [...new Set(strategies.map(marketOf))];
}

/** The strategies of one standing and one market; `null` is every market. */
export function filterSaved<T extends Pick<SavedStrategy, "symbol" | "frequency" | "standing">>(
  strategies: readonly T[],
  standing: StandingFilter,
  market: string | null,
): T[] {
  return strategies.filter(
    (strategy) => (standing === "all" || strategy.standing === standing) && (market === null || marketOf(strategy) === market),
  );
}

/** How many strategies each standing filter would show, within a market (`null`: all). */
export function standingCounts(
  strategies: readonly Pick<SavedStrategy, "symbol" | "frequency" | "standing">[],
  market: string | null,
): Record<StandingFilter, number> {
  const shown = filterSaved(strategies, "all", market);
  return {
    all: shown.length,
    validated: shown.filter((strategy) => strategy.standing === "validated").length,
    candidate: shown.filter((strategy) => strategy.standing === "candidate").length,
  };
}

/** Whether a strategy's bars can be incubated: a day or less. */
export function canIncubate(strategy: Pick<SavedStrategy, "frequency">): boolean {
  return (INCUBATION_FREQUENCIES as readonly string[]).includes(strategy.frequency);
}

/**
 * The incubation of a saved strategy: its definition, its market and its bars, with the costs
 * of where it trades (a search does not keep the costs it was found with) and the default
 * capital. `null` if its bars cannot be incubated.
 */
export function incubationOf(strategy: Pick<SavedStrategy, "symbol" | "frequency" | "strategy">): IncubationRequest | null {
  if (!canIncubate(strategy)) return null;
  return {
    symbol: strategy.symbol,
    strategy: strategy.strategy,
    frequency: strategy.frequency as Frequency,
    profile: null,
    commission_bps: null,
    initial_capital: INCUBATION_DEFAULTS.initialCapital,
  };
}

/** A stable key for a strategy of the registry: its search and its definition. */
export function savedKey(strategy: Pick<SavedStrategy, "search_id" | "definition_hash">): string {
  return `${strategy.search_id}/${strategy.definition_hash}`;
}
