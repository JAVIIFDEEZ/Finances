/**
 * The Laboratory (ADR-0060, ADR-0061): what the screen decides from the API's answer, as pure
 * functions. The API lists every candidate its gate tested and the search generation by
 * generation; these say how a request is built, which colour a standing wears, how many were
 * robust and validated, and what the search's chart and its table show.
 */

import type { Schemas } from "@/lib/api/client";
import type { Finding, Preset } from "@/lib/util/robustness";

export type Laboratory = Schemas["LaboratoryOut"];
export type LaboratoryRequest = Schemas["LaboratoryIn"];
export type Candidate = Laboratory["candidates"][number];
export type Standing = Candidate["standing"];
export type Generation = Laboratory["generations"][number];

/** The sides a search can explore; `auto` lets each strategy's side evolve. */
export const DIRECTIONS = ["long", "short", "both", "auto"] as const;
export type Direction = (typeof DIRECTIONS)[number];

/** The standings, from the strongest claim to none. */
export const STANDINGS: readonly Standing[] = ["validated", "candidate", "rejected"];

/** The request of a form: optional figures left out when empty, so the preset's apply. */
export function laboratoryRequest(form: {
  symbol: string;
  start: string;
  end: string;
  profile: string;
  commission: string;
  initialCapital: number;
  preset: Preset;
  direction: Direction | "";
  seed: string;
}): LaboratoryRequest {
  const whole = (text: string): number | null => {
    const value = text.trim() === "" ? Number.NaN : Number(text);
    return Number.isInteger(value) && value >= 0 ? value : null;
  };
  const commission = form.commission.trim() === "" ? null : Number(form.commission);
  return {
    symbol: form.symbol.trim().toUpperCase(),
    start: form.start || null,
    end: form.end || null,
    profile: form.profile || null,
    commission_bps: commission !== null && Number.isFinite(commission) ? commission : null,
    initial_capital: form.initialCapital,
    preset: form.preset,
    direction: form.direction || null,
    seed: whole(form.seed),
  };
}

/** Colour of a standing: validated is good news, a candidate calls for care, rejected is no claim. */
export function standingTone(standing: Standing): "good" | "warning" | "neutral" {
  if (standing === "validated") return "good";
  return standing === "candidate" ? "warning" : "neutral";
}

/** Why a candidate is not robust: its main weakness (`null` for a robust one, or without one). */
export function mainWeakness(candidate: Pick<Candidate, "verdict">): Finding | null {
  return candidate.verdict.verdict === "robust" ? null : (candidate.verdict.weaknesses[0] ?? null);
}

/** How many candidates the gate tested, how many were robust and how many the holdout validated. */
export function tally(result: Pick<Laboratory, "candidates">): { tested: number; robust: number; validated: number } {
  const robust = result.candidates.filter((c) => c.standing !== "rejected").length;
  const validated = result.candidates.filter((c) => c.standing === "validated").length;
  return { tested: result.candidates.length, robust, validated };
}

/** A generation's place on the chart: `7`, or `2·7` (round and generation) with several rounds. */
export function generationLabel(generation: Pick<Generation, "round" | "index">, rounds: number): string {
  return rounds > 1 ? `${generation.round + 1}·${generation.index + 1}` : `${generation.index + 1}`;
}

/** The search's chart: each generation's label, its best fitness and the mean (`null`: none). */
export function searchSeries(result: Pick<Laboratory, "generations" | "rounds">): {
  labels: string[];
  best: (number | null)[];
  mean: (number | null)[];
} {
  return {
    labels: result.generations.map((g) => generationLabel(g, result.rounds)),
    best: result.generations.map((g) => g.best ?? null),
    mean: result.generations.map((g) => g.mean ?? null),
  };
}

/** Each round as its last generation left it: the table next to the search's chart. */
export function roundSummaries(result: Pick<Laboratory, "generations">): { round: number; generations: number; best: number | null; evaluations: number }[] {
  const rounds = new Map<number, Generation[]>();
  for (const generation of result.generations) rounds.set(generation.round, [...(rounds.get(generation.round) ?? []), generation]);
  return [...rounds.entries()].map(([round, generations]) => {
    const last = generations[generations.length - 1];
    return { round: round + 1, generations: generations.length, best: last?.best ?? null, evaluations: last?.evaluations ?? 0 };
  });
}

/** The first characters of a definition hash: enough to tell candidates apart on screen. */
export function shortHash(hash: string): string {
  return hash.slice(0, 10);
}
