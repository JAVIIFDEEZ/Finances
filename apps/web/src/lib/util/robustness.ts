/**
 * The robustness of a strategy (ADR-0055): what the screen decides from the API's answer, as
 * pure functions. The API gives codes and figures; these say which colour a verdict wears,
 * with which figures each finding is phrased, and what each control's row shows.
 */

import type { Schemas } from "@/lib/api/client";
import type { Formatter } from "@/lib/i18n/format";
import { sharpeBins } from "@/lib/util/parameterSpace";

export type Robustness = Schemas["RobustnessOut"];
export type Finding = Schemas["FindingCode"];
export type Verdict = Robustness["verdict"]["verdict"];
export type ComponentCode = "pbo" | "dsr" | "walk_forward" | "bootstrap" | "permutation";

/** The controls, in the order the screen lists them. */
export const COMPONENTS: readonly ComponentCode[] = ["pbo", "dsr", "walk_forward", "bootstrap", "permutation"];

/** Budgets the API offers: from tens to hundreds of backtests. */
export const PRESETS = ["fast", "balanced", "thorough"] as const;
export type Preset = (typeof PRESETS)[number];

/** Colour of a verdict, by what it means for whoever would trade the strategy. */
export function verdictTone(verdict: Verdict): "good" | "warning" | "critical" {
  if (verdict === "robust") return "good";
  return verdict === "fragile" ? "warning" : "critical";
}

/** The indicator that drifts most, with its drift (`null` if none was measured). */
export function worstDrift(result: Robustness): { indicator: string; drift: number } | null {
  let worst: { indicator: string; drift: number } | null = null;
  for (const entry of result.bias.drift) {
    if (entry.max_drift == null) continue;
    if (worst === null || entry.max_drift > worst.drift) worst = { indicator: entry.indicator, drift: entry.max_drift };
  }
  return worst;
}

/** The figures a finding is phrased with (its message's placeholders). */
export function findingValues(finding: Finding, result: Robustness, fmt: Formatter): Record<string, string> {
  switch (finding) {
    case "lookahead":
      return { leaks: fmt.number(result.bias.leaks, 0), checked: fmt.number(result.bias.checked, 0) };
    case "high_pbo":
    case "low_pbo":
      return { pbo: fmt.percent(result.overfitting?.pbo ?? null, 0) };
    case "low_dsr":
    case "solid_dsr":
      return { dsr: fmt.number(result.deflated?.dsr ?? null, 2) };
    case "low_walk_forward":
    case "consistent_walk_forward":
      return { efficiency: fmt.number(result.walk_forward.efficiency ?? null, 2) };
    case "not_significant":
    case "significant":
      return { p: fmt.number(result.permutation.p_value ?? null, 3) };
    case "unlikely_profit":
      return { share: fmt.percent(result.bootstrap?.profit_share ?? null, 0) };
    case "recursive_instability": {
      const worst = worstDrift(result);
      return { indicator: worst?.indicator ?? "—", drift: fmt.percent(worst?.drift ?? null, 0) };
    }
  }
}

/** A control's part of the score, from 0 to 100 (`null` if it was not measured). */
export function componentScore(result: Robustness, component: ComponentCode): number | null {
  const part = result.verdict.components[component];
  return part === undefined ? null : Math.round(part * 100);
}

/** With how many configurations the Sharpe ratio was compared, and where they came from. */
export function comparedWith(result: Robustness): number | null {
  if (result.trials === "search") return result.deflated?.trials ?? null;
  const configurations = result.overfitting?.configurations;
  return configurations === undefined ? null : configurations - 1; // the strategy is one of them
}

export type Permutation = Schemas["PermutationOut"];

/** The null of a permutation test, drawn: what it holds and where the strategy stands in it. */
export interface NullView {
  /** Histogram of the best Sharpe ratio of each shuffle that traded; the strategy's own inside its range. */
  bins: { lower: number; upper: number; count: number }[];
  /** The strategy's annualised Sharpe ratio on the history as it was. */
  observed: number;
  /** Share of the shuffles it scores more than. */
  percentile: number;
  /** How many shuffles that is, of {@link Permutation.permutations}. */
  beaten: number;
}

/**
 * A permutation test as a null to draw (ADR-0053), or `null` when there is none: the strategy
 * did not trade, no shuffle traded, or the result was kept before the null was published.
 */
export function nullView(permutation: Permutation): NullView | null {
  const observed = permutation.observed ?? null;
  const percentile = permutation.percentile ?? null;
  const null_ = permutation.null ?? [];
  if (observed === null || percentile === null || null_.length === 0) return null;
  return {
    bins: sharpeBins(null_, [observed]),
    observed,
    percentile,
    beaten: Math.round(percentile * permutation.permutations),
  };
}
