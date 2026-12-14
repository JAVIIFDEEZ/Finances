/**
 * The record of predictions (ADR-0070, ADR-0071): what the screen decides from the direction
 * model's live calls, as pure functions. The API says what each call said, how it turned out
 * and what they are worth together; these say how to colour them, what to ask for and how to
 * draw the hits over time.
 */

import type { Schemas } from "@/lib/api/client";

export type PredictionCall = Schemas["PredictionCallOut"];
export type PredictionHistory = Schemas["PredictionHistoryOut"];
export type TrackRecord = Schemas["TrackRecordOut"];
export type LiveHits = Schemas["LiveHitsOut"];
export type Drift = TrackRecord["drift"];
export type Outcome = PredictionCall["outcome"]["status"];
export type DirectionRequest = Schemas["DirectionIn"];

/** Bar frequencies the screen offers for the direction model. */
export const FREQUENCIES = ["1d", "1w", "4h", "1h"] as const satisfies readonly NonNullable<DirectionRequest["frequency"]>[];
export type DirectionFrequency = (typeof FREQUENCIES)[number];
/** The message that names a call's bars ("Semanales"), or `null` for a code the screen does not offer. */
export function frequencyKey(frequency: string): `predictions.frequency.${DirectionFrequency}` | null {
  return (FREQUENCIES as readonly string[]).includes(frequency) ? `predictions.frequency.${frequency as DirectionFrequency}` : null;
}
/** Most bars ahead the API accepts (`MAX_DIRECTION_HORIZON`). */
export const MAX_HORIZON = 60;
/** Largest conformal error rate the API accepts (`MAX_ALPHA`). */
export const MAX_ALPHA = 0.5;
/** Calls the history lists. */
export const HISTORY_LIMIT = 100;

/** What the form holds, as typed. */
export interface DirectionForm {
  symbol: string;
  frequency: DirectionFrequency;
  horizon: number;
  alpha: number;
  start: string;
}

export const DIRECTION_DEFAULTS: DirectionForm = { symbol: "BTC/USDT", frequency: "1d", horizon: 5, alpha: 0.1, start: "" };

/** The direction job to queue: no `end`, so that its call is on the latest bar and is kept. */
export function directionRequest(form: DirectionForm): DirectionRequest {
  const start = form.start.trim();
  return {
    symbol: form.symbol.trim(),
    frequency: form.frequency,
    horizon: form.horizon,
    alpha: form.alpha,
    ...(start ? { start } : {}),
  };
}

/** Why the form cannot be sent, as message keys; none when it can. */
export function formProblems(form: DirectionForm): ("symbol" | "horizon" | "alpha")[] {
  const problems: ("symbol" | "horizon" | "alpha")[] = [];
  if (!form.symbol.trim()) problems.push("symbol");
  if (!Number.isInteger(form.horizon) || form.horizon < 1 || form.horizon > MAX_HORIZON) problems.push("horizon");
  if (!Number.isFinite(form.alpha) || form.alpha <= 0 || form.alpha > MAX_ALPHA) problems.push("alpha");
  return problems;
}

/** The symbol to filter the record by; `undefined` for every symbol. */
export function symbolFilter(text: string): string | undefined {
  const symbol = text.trim();
  return symbol ? symbol : undefined;
}

/** Colour of the drift: a status, so the status colours, with `insufficient` neutral. */
export function driftTone(drift: Drift): "neutral" | "good" | "warning" | "critical" {
  switch (drift) {
    case "ok":
      return "good";
    case "watch":
      return "warning";
    case "drift":
      return "critical";
    default:
      return "neutral";
  }
}

/** Colour of a call's outcome: only what will never be resolved is flagged. */
export function outcomeTone(status: Outcome): "neutral" | "accent" | "warning" {
  if (status === "pending") return "accent";
  if (status === "gap" || status === "lost") return "warning";
  return "neutral";
}

/** The hits per stretch of consecutive calls and what they promised, at each stretch's last call. */
export function windowLines(record: Pick<TrackRecord, "windows">): { hits: { time: string; value: number | null }[]; promised: { time: string; value: number | null }[] } {
  return {
    hits: record.windows.map((window) => ({ time: window.last, value: window.hits.rate })),
    promised: record.windows.map((window) => ({ time: window.last, value: window.hits.promised })),
  };
}

/** Calls still waiting for their bar, and how many of them are already due. */
export function waiting(calls: readonly { due: string; outcome: { status: Outcome } }[], now: Date): { pending: number; overdue: number } {
  const pending = calls.filter((call) => call.outcome.status === "pending");
  return { pending: pending.length, overdue: pending.filter((call) => new Date(call.due).getTime() <= now.getTime()).length };
}
