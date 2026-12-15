/**
 * Presentation of an issuer's valuation (ADR-0083): how its multiples are grouped, worded
 * and drawn. Pure functions: the API sends each session's multiples and the percentiles
 * already computed, point in time; nothing is recomputed or filled here.
 */

import type { Schemas } from "@/lib/api/client";
import type { Formatter } from "@/lib/i18n/format";

export type Valuation = Schemas["ValuationOut"];
export type ValuationPoint = Schemas["ValuationPointOut"];
export type MultipleKey = keyof Schemas["MultiplesOut"];

/** The windows offered, in years, of the history and of the percentiles. */
export const WINDOWS = [1, 3, 5, 10] as const;
export type Window = (typeof WINDOWS)[number];

/** The multiples by family, each with the key of its note in the methodology (ADR-0057). */
export const MULTIPLE_GROUPS: readonly { group: "size" | "multiples" | "yields"; note: string; multiples: readonly MultipleKey[] }[] = [
  { group: "size", note: "market_cap_and_ev", multiples: ["market_cap", "enterprise_value"] },
  { group: "multiples", note: "valuation_multiples", multiples: ["price_to_earnings", "ev_to_ebitda", "price_to_book", "price_to_sales", "ev_to_sales"] },
  { group: "yields", note: "valuation_yields", multiples: ["earnings_yield", "free_cash_flow_yield", "dividend_yield", "shareholder_yield"] },
];

/** The multiples that can be drawn over time, one at a time (one unit, one axis). */
export const CHART_MULTIPLES: readonly MultipleKey[] = ["price_to_earnings", "ev_to_ebitda", "price_to_book", "price_to_sales", "free_cash_flow_yield", "dividend_yield"];

const AMOUNTS: ReadonlySet<MultipleKey> = new Set(["market_cap", "enterprise_value"]);
const YIELDS: ReadonlySet<MultipleKey> = new Set(["earnings_yield", "free_cash_flow_yield", "dividend_yield", "shareholder_yield"]);

/** Whether a multiple is a yield (a share of the price: higher is cheaper). */
export function isYield(key: MultipleKey): boolean {
  return YIELDS.has(key);
}

/** The family a multiple belongs to: the note that explains it. */
export function noteOf(key: MultipleKey): string {
  return MULTIPLE_GROUPS.find((group) => group.multiples.includes(key))?.note ?? "valuation_multiples";
}

/** A multiple as text: an amount, a yield or a number of times. Never ``NaN``: «—». */
export function multipleText(key: MultipleKey, value: number | null | undefined, fmt: Formatter, currency: string): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (AMOUNTS.has(key)) return `${fmt.compact(value)} ${currency}`;
  if (YIELDS.has(key)) return fmt.percent(value, 1);
  return `${fmt.number(value, 1)}×`;
}

/** A percentile as text, from 0 to 100 (``73``), or «—» when the window cannot rank the last session. */
export function percentileText(value: number | null | undefined, fmt: Formatter): string {
  return value == null || !Number.isFinite(value) ? "—" : fmt.number(value * 100, 0);
}

/** The zones of a percentile's reading: the cheapest fifth of its history, and the dearest. */
export const CHEAP_ZONE = 0.8;
export const DEAR_ZONE = 0.2;

/** How the last session reads against its own history: cheap, dear or within its range. */
export function reading(key: MultipleKey, percentile: number | null | undefined): "cheap" | "dear" | "middle" | null {
  const value = cheapness(key, percentile);
  if (value === null) return null;
  return value >= CHEAP_ZONE ? "cheap" : value <= DEAR_ZONE ? "dear" : "middle";
}

/**
 * How cheap the last session is against its own history, from 0 (dearest) to 1 (cheapest):
 * a price multiple low in its window is cheap; a yield high in its window is. ``null`` when
 * the percentile is undefined.
 */
export function cheapness(key: MultipleKey, percentile: number | null | undefined): number | null {
  if (percentile == null || !Number.isFinite(percentile) || AMOUNTS.has(key)) return null;
  return YIELDS.has(key) ? percentile : 1 - percentile;
}

/** A multiple on each session of the window, oldest first: an undefined value is a gap. */
export function historyPoints(data: Valuation, key: MultipleKey): { time: string; value: number | null }[] {
  return data.history.map((point) => {
    const value = point.multiples[key];
    return { time: point.day, value: value != null && Number.isFinite(value) ? value : null };
  });
}

/** Whether a multiple has a value on some session of the window (otherwise it is not drawn). */
export function isDrawable(data: Valuation, key: MultipleKey): boolean {
  return data.history.some((point) => {
    const value = point.multiples[key];
    return value != null && Number.isFinite(value);
  });
}

/**
 * How many sessions of the window have a value of ``key``: the N its percentile ranks the
 * last session among (the API sends the window's sessions only).
 */
export function sessionsWithValue(data: Valuation, key: MultipleKey): number {
  return data.history.filter((point) => {
    const value = point.multiples[key];
    return value != null && Number.isFinite(value);
  }).length;
}

/** A split's ratio as it is usually written: ``4:1``, or ``1:10`` for a reverse split. */
export function splitText(ratio: number, fmt: Formatter): string {
  if (!Number.isFinite(ratio) || ratio <= 0) return "—";
  return ratio >= 1 ? `${fmt.number(ratio, ratio % 1 === 0 ? 0 : 2)}:1` : `1:${fmt.number(1 / ratio, (1 / ratio) % 1 === 0 ? 0 : 2)}`;
}
