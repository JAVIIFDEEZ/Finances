/**
 * Presentation helpers of the trade tape (ADR-0073): the windows and thresholds offered, the
 * session VWAP and its bands on the bars, and the large prints as one mark per bar. The API
 * sends what the venue printed; nothing here fills in a bar without trades.
 */

import type { Schemas } from "@/lib/api/client";

export type Tape = Schemas["TapeOut"];
export type TapeBar = Schemas["TapeBarOut"];
export type TapePrint = Schemas["TapePrintOut"];

/** Minutes of trades read at once: a busy pair prints thousands a minute. */
export const TAPE_WINDOWS = ["5", "15", "30"] as const;
export type TapeWindow = (typeof TAPE_WINDOWS)[number];

/** How a print is called large: the largest 1 % or 0.1 % of the window, or 100,000 dollars. */
export const THRESHOLDS = ["p99", "p999", "usd100k"] as const;
export type Threshold = (typeof THRESHOLDS)[number];

/** Quote assets worth about a dollar: a threshold in dollars only makes sense in them. */
const DOLLARS: ReadonlySet<string> = new Set(["USD", "USDT", "USDC", "FDUSD", "TUSD", "DAI"]);

/** The quote asset of a pair (``BTC/USDT`` → ``USDT``), or ``null`` for anything else. */
export function quoteOf(symbol: string): string | null {
  const parts = symbol.split("/");
  return parts.length === 2 && parts[1] ? parts[1] : null;
}

/** The thresholds a pair can use: one in dollars only when it is quoted in them. */
export function thresholdsFor(symbol: string): readonly Threshold[] {
  const quote = quoteOf(symbol);
  return quote !== null && DOLLARS.has(quote) ? THRESHOLDS : THRESHOLDS.filter((item) => item !== "usd100k");
}

/** The threshold chosen while the pair can use it, else the largest 1 %. */
export function chosenThreshold(offered: readonly Threshold[], chosen: Threshold): Threshold {
  return offered.includes(chosen) ? chosen : "p99";
}

/** The query of a threshold: a percentile of the window's prints, or a value in the quote. */
export function thresholdQuery(threshold: Threshold): { percentile?: number; min_notional?: number } {
  switch (threshold) {
    case "p99":
      return { percentile: 99 };
    case "p999":
      return { percentile: 99.9 };
    case "usd100k":
      return { min_notional: 100_000 };
  }
}

export interface VwapLines {
  vwap: Map<string, number | null>;
  /** ``vwap ± k sigma`` for k = 1 and 2, in that order. */
  bands: { k: number; upper: Map<string, number | null>; lower: Map<string, number | null> }[];
}

/** The session VWAP after each bar and its bands; a bar whose VWAP is unknown leaves a gap. */
export function vwapLines(bars: readonly TapeBar[]): VwapLines {
  const vwap = new Map<string, number | null>();
  const bands = [1, 2].map((k) => ({ k, upper: new Map<string, number | null>(), lower: new Map<string, number | null>() }));
  for (const bar of bars) {
    const centre = bar.vwap ?? null;
    const sigma = bar.sigma ?? null;
    vwap.set(bar.time, centre);
    for (const band of bands) {
      band.upper.set(bar.time, centre === null || sigma === null ? null : centre + band.k * sigma);
      band.lower.set(bar.time, centre === null || sigma === null ? null : centre - band.k * sigma);
    }
  }
  return { vwap, bands };
}

/** The bars' aggressor delta, one value per bar (null where the venue does not say). */
export function deltaValues(bars: readonly TapeBar[]): Map<string, number | null> {
  return new Map(bars.map((bar) => [bar.time, bar.delta ?? null]));
}

export interface LargeMark {
  /** The bar it is drawn on, as the bars write their time. */
  time: string;
  count: number;
  bought: number;
  sold: number;
  /** Bought minus sold value; ``null`` when the venue does not say who was the aggressor. */
  net: number | null;
}

/**
 * The large prints gathered on the bar each fell in: one mark per bar, so that a burst of
 * whales does not bury the candles. A print in a minute the window does not cover whole has
 * no bar and no mark (it is still in the table).
 */
export function largeMarks(prints: readonly TapePrint[], bars: readonly TapeBar[], minutes: number): LargeMark[] {
  const length = minutes * 60_000;
  const byOpen = new Map(bars.map((bar) => [Date.parse(bar.time), bar.time]));
  const marks = new Map<string, LargeMark>();
  for (const print of prints) {
    const open = Math.floor(Date.parse(print.time) / length) * length;
    const time = byOpen.get(open);
    if (time === undefined) continue;
    const mark = marks.get(time) ?? { time, count: 0, bought: 0, sold: 0, net: 0 };
    mark.count += 1;
    if (print.buy === true) mark.bought += print.notional;
    else if (print.buy === false) mark.sold += print.notional;
    mark.net = print.buy == null || mark.net === null ? null : mark.bought - mark.sold;
    marks.set(time, mark);
  }
  return bars.flatMap((bar) => marks.get(bar.time) ?? []);
}

/** The direction a mark is drawn in: who pushed harder, or neither. */
export function markDirection(mark: LargeMark): "bullish" | "bearish" | "neutral" {
  if (mark.net === null || mark.net === 0) return "neutral";
  return mark.net > 0 ? "bullish" : "bearish";
}

/** The largest prints by value, largest first (ties: the earlier first). */
export function largestPrints(prints: readonly TapePrint[], count: number): TapePrint[] {
  return [...prints].sort((a, b) => b.notional - a.notional || a.time.localeCompare(b.time)).slice(0, count);
}

/** The time of day of a print in UTC, to the second (``14:02:03``), as the API writes it. */
export function clockTime(time: string): string {
  const match = /T(\d{2}:\d{2}:\d{2})/.exec(time);
  return match?.[1] ?? time;
}

/** Whether the session VWAP started with the window, not at the session's open. */
export function startsWithWindow(tape: Tape): boolean {
  return tape.vwap.since !== null && tape.vwap.since !== undefined && Date.parse(tape.vwap.since) === Date.parse(tape.start);
}
