/**
 * Copying a leader (ADR-0062): what the screen decides from a leader's trades and from a copy,
 * as pure functions.
 */

import type { Schemas } from "@/lib/api/client";

export type Copy = Schemas["CopyOut"];
export type CopyRequest = Schemas["CopyIn"];
export type LeaderTradeIn = Schemas["LeaderTradeIn"];

/** The longest delay the screen offers, in bars (the API takes up to 60). */
export const DELAYS = [0, 1, 2, 3, 5, 10] as const;

/**
 * A SYNTHETIC leader's trades, to show the format: when they traded, the side, how much, at
 * what price and, if later, when it became public. Times with their offset (`Z`, `+01:00`).
 */
export const EXAMPLE_TRADES = [
  "# executed_at, side, quantity, price, published_at",
  "2024-03-04T10:15:00+01:00, buy, 100, 4.10",
  "2024-05-13T11:40:00+02:00, sell, 40, 4.45, 2024-05-15T18:00:00+02:00",
  "2024-06-03T09:30:00+02:00, sell, 60, 4.62",
].join("\n");

/** Why a line could not be read: its number (from 1) and what is wrong with it. */
export interface LineProblem {
  line: number;
  problem: "fields" | "timezone" | "side" | "quantity" | "price" | "published";
}

const SIDES: Record<string, LeaderTradeIn["side"]> = { buy: "buy", sell: "sell", compra: "buy", venta: "sell" };

/** An ISO 8601 date and time with its offset: a trade without one is ambiguous. */
const ZONED = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/i;

/** The same instant written with a `T`, as the API reads it. */
const iso = (text: string): string => text.replace(" ", "T");

function positive(text: string, decimalComma: boolean): number | null {
  const value = Number(decimalComma ? text.replace(",", ".") : text);
  return Number.isFinite(value) && value > 0 ? value : null;
}

/**
 * The trades of a text, one per line: `executed_at, side, quantity, price[, published_at]`.
 *
 * Separated by commas, or by semicolons or tabs (then a decimal comma is read too). Blank lines
 * and lines starting with `#` are skipped. Nothing is guessed: a line that cannot be read is
 * returned as a problem, and no trade is sent until every line reads.
 */
export function parseTrades(text: string): { trades: LeaderTradeIn[]; problems: LineProblem[] } {
  const trades: LeaderTradeIn[] = [];
  const problems: LineProblem[] = [];
  text.split(/\r?\n/).forEach((raw, index) => {
    const line = raw.trim();
    if (line === "" || line.startsWith("#")) return;
    const decimalComma = /[;\t]/.test(line);
    const fields = line.split(decimalComma ? /[;\t]/ : ",").map((field) => field.trim());
    const at = index + 1;
    if (fields.length < 4 || fields.length > 5) return void problems.push({ line: at, problem: "fields" });
    const [executed, sideText, quantityText, priceText, published] = fields as [string, string, string, string, string?];
    if (!ZONED.test(executed)) return void problems.push({ line: at, problem: "timezone" });
    const side = SIDES[sideText.toLowerCase()];
    if (!side) return void problems.push({ line: at, problem: "side" });
    const quantity = positive(quantityText, decimalComma);
    if (quantity === null) return void problems.push({ line: at, problem: "quantity" });
    const price = positive(priceText, decimalComma);
    if (price === null) return void problems.push({ line: at, problem: "price" });
    if (published !== undefined && published !== "") {
      if (!ZONED.test(published) || Date.parse(published) < Date.parse(executed)) return void problems.push({ line: at, problem: "published" });
    }
    trades.push({
      executed_at: iso(executed),
      published_at: published ? iso(published) : null,
      side,
      quantity,
      price,
    });
  });
  return { trades, problems };
}

/** The request of a form, or `null` while a line of its trades cannot be read. */
export function copyRequest(form: { symbol: string; leader: string; source: string; trades: string; delays: number; start: string; end: string }): CopyRequest | null {
  const { trades, problems } = parseTrades(form.trades);
  if (problems.length > 0 || trades.length === 0) return null;
  return {
    symbol: form.symbol.trim().toUpperCase(),
    leader: form.leader.trim() || "—",
    source: form.source.trim() || "manual",
    trades,
    delays: form.delays,
    start: form.start || null,
    end: form.end || null,
  };
}

/** One step from what the leader earned to what the copy earns at a delay. */
export interface GapStep {
  step: "leader" | "bars" | "costs" | "delay";
  /** The return after this step (the leader's for the first). */
  value: number;
  /** What this step took from the one before (`null` for the leader). */
  taken: number | null;
}

/**
 * From the leader's return to the copy's at `delay`: the bars, the costs and the delay, each
 * with what it took. Empty without a leader's return (not one purchase in the period).
 */
export function gapSteps(data: Pick<Copy, "leader_return" | "frictionless_return" | "copy_return" | "delays">, delay: number): GapStep[] {
  if (data.leader_return === null || data.leader_return === undefined) return [];
  const delayed = data.delays.find((d) => d.delay === delay);
  const steps: GapStep[] = [
    { step: "leader", value: data.leader_return, taken: null },
    { step: "bars", value: data.frictionless_return, taken: data.leader_return - data.frictionless_return },
    { step: "costs", value: data.copy_return, taken: data.frictionless_return - data.copy_return },
  ];
  if (delayed && delay > 0) steps.push({ step: "delay", value: delayed.total_return, taken: data.copy_return - delayed.total_return });
  return steps;
}

/** The last delay whose copy still earns, or `null` if not even the first does. */
export function lastEarningDelay(delays: Copy["delays"]): number | null {
  let last: number | null = null;
  for (const run of delays) {
    if (run.total_return > 0) last = run.delay;
    else break;
  }
  return last;
}

/** The trades the copy left out, by reason, with how many (only the reasons that happened). */
export function leftOut(data: Pick<Copy, "outside" | "uncopied" | "unmatched_sales" | "off_range">): { reason: "outside" | "uncopied" | "unmatched" | "offRange"; count: number }[] {
  const reasons = [
    { reason: "outside", count: data.outside },
    { reason: "uncopied", count: data.uncopied },
    { reason: "unmatched", count: data.unmatched_sales },
    { reason: "offRange", count: data.off_range ?? 0 },
  ] as const;
  return reasons.filter((r) => r.count > 0).map((r) => ({ ...r }));
}
