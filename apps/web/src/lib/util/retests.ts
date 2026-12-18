/**
 * The retest cascade of a strategy (ADR-0063): what the screen decides from it, as pure
 * functions. Each retest passes, fails or could not measure (`null`); the strategy survives
 * when none failed and all measured. A retest that could not measure never reads as passed.
 */

import type { Schemas } from "@/lib/api/client";

export type Retests = Schemas["RetestsOut"];
export type RetestsRequest = Schemas["RetestsIn"];
export type RetestCode = Retests["checks"][number]["retest"];
export type Regime = NonNullable<Retests["regimes"]>["current"];
/** The tone of a badge, as `Badge` takes it. */
export type Tone = "neutral" | "good" | "warning" | "critical";

/** The retests in the order the cascade runs them. */
export const RETESTS: readonly RetestCode[] = ["noise", "starting_bar", "skipped_trades", "parameter_sensitivity", "temporal_stability"];

/** The methodology note of each retest, and of the cascade read as a whole. */
export const RETEST_NOTES: Readonly<Record<RetestCode | "cascade" | "regimes", string>> = {
  cascade: "retest_cascade",
  noise: "retest_noise",
  starting_bar: "retest_starting_bar",
  skipped_trades: "retest_skipped_trades",
  parameter_sensitivity: "retest_sensitivity",
  temporal_stability: "retest_stability",
  regimes: "volatility_regimes",
};

/** The regimes from the calmest. */
export const REGIMES: readonly Regime[] = ["calm", "normal", "turbulent"];

/** Histories with noise a request may ask for (the API's `MAX_NOISE_RUNS`). */
export const MAX_NOISE_RUNS = 50;

/** A retest passed (good), failed (critical) or could not measure (neutral: not a pass). */
export function checkTone(passed: boolean | null | undefined): Tone {
  if (passed === true) return "good";
  if (passed === false) return "critical";
  return "neutral";
}

/** How the cascade ended: survived, failed one, or survived what it could measure. */
export type Survival = "survived" | "failed" | "unmeasured";

export function survival(data: Pick<Retests, "survived">): Survival {
  if (data.survived === true) return "survived";
  if (data.survived === false) return "failed";
  return "unmeasured";
}

export function survivalTone(found: Survival): Tone {
  return found === "survived" ? "good" : found === "failed" ? "critical" : "warning";
}

/** What a retest measured, read against what it needs: a share of `count` and its threshold. */
export interface Headline {
  share: number;
  count: number;
  threshold: number;
}

/** Share of periods a stable profit needs positive (half), as the core decides it. */
export const STABLE_POSITIVE = 0.5;

/** The figure each retest is decided by, or `null` where it could not measure. */
export function headline(data: Retests, retest: RetestCode): Headline | null {
  switch (retest) {
    case "noise":
      return data.noise ? { share: data.noise.positive, count: data.noise.sharpes.length, threshold: data.noise.threshold } : null;
    case "starting_bar":
      return data.starting_bar ? { share: data.starting_bar.positive, count: data.starting_bar.starts.length, threshold: data.starting_bar.threshold } : null;
    case "skipped_trades":
      return data.skipped ? { share: data.skipped.profitable, count: data.skipped.runs, threshold: data.skipped.threshold } : null;
    case "parameter_sensitivity":
      return data.sensitivity ? { share: data.sensitivity.positive, count: data.sensitivity.sharpes.length, threshold: data.sensitivity.threshold } : null;
    case "temporal_stability": {
      const stability = data.stability;
      if (!stability || stability.profits.length === 0) return null;
      return { share: stability.positive / stability.profits.length, count: stability.profits.length, threshold: STABLE_POSITIVE };
    }
  }
}

/** Whether a check of the cascade passed, failed or could not measure, by retest. */
export function checksOf(data: Pick<Retests, "checks">): Record<RetestCode, boolean | null> {
  const found = Object.fromEntries(RETESTS.map((retest) => [retest, null])) as Record<RetestCode, boolean | null>;
  for (const check of data.checks) found[check.retest] = check.passed ?? null;
  return found;
}

/** The Sharpe ratios that were measured: a run where the strategy never traded has none. */
export function measured(sharpes: readonly (number | null)[]): number[] {
  return sharpes.filter((sharpe): sharpe is number => sharpe !== null && Number.isFinite(sharpe));
}
