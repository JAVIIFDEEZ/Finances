/**
 * The direction model (ADR-0069): what the screens decide from its answer, as pure functions.
 * The API says what the model called and what its out-of-sample answers are worth; these say
 * how to colour them and how far each falls from its own yardstick.
 */

import type { Schemas } from "@/lib/api/client";

export type Direction = Schemas["DirectionOut"];
export type { DirectionJob } from "@/lib/util/jobs";
export type DirectionCall = NonNullable<Direction["call"]>;
export type DirectionVerdict = Schemas["DirectionAssessmentOut"]["verdict"];
type HitRate = Schemas["HitRateOut"];
type Conformal = Schemas["ConformalOut"];

/** A call that says up or down, as opposed to an abstention. */
export function isDecided(call: Direction["call"]): call is "up" | "down" {
  return call === "up" || call === "down";
}

/** Colour of a verdict by what it means for whoever reads the call. */
export function verdictTone(verdict: DirectionVerdict): "good" | "warning" | "neutral" {
  if (verdict === "edge") return "good";
  if (verdict === "weak") return "warning";
  return "neutral";
}

/** The hit rate over always calling the majority class, with its interval's ends. */
export function edgeOverBaseline(hit: HitRate): { edge: number; low: number; high: number } {
  return { edge: hit.accuracy - hit.baseline, low: hit.low - hit.baseline, high: hit.high - hit.baseline };
}

/**
 * How far the conformal sets' coverage on rows they were not calibrated on falls from what
 * they promised (`1 - alpha`): negative when they miss more than promised; `null` without it.
 */
export function coverageGap(conformal: Conformal | null | undefined): number | null {
  const holdout = conformal?.holdout;
  if (!conformal || !holdout || holdout.observations === 0) return null;
  return holdout.covered - (1 - conformal.alpha);
}

/**
 * Whether the conformal sets held both directions on every row they were judged on: then
 * their coverage is complete by construction and says nothing for the model.
 */
export function setsAlwaysBoth(conformal: Conformal | null | undefined): boolean {
  const holdout = conformal?.holdout;
  return Boolean(holdout && holdout.observations > 0 && holdout.both >= 1);
}
