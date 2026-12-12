import type { components } from "@/lib/api/schema";

type Schemas = components["schemas"];

export type Conviction = Schemas["ConvictionOut"];
export type ConvictionRequest = Schemas["ConvictionIn"];
export type BarrierLabels = Schemas["BarrierLabelsOut"];
export type Tone = "neutral" | "good" | "warning";

/** Methodology notes of conviction sizing (ADR-0065, ADR-0066): the labels, the model, the sizing. */
export const CONVICTION_NOTES = { barrier: "triple_barrier", meta: "meta_model", sizing: "conviction_sizing" } as const;

/** What a conviction overlay says: refused, unmeasured, or whether it raised the Sharpe ratio. */
export type ConvictionVerdict = "refused" | "unmeasured" | "improves" | "worsens";

export function convictionVerdict(data: Conviction): ConvictionVerdict {
  if (!data.applied) return "refused";
  if (data.improves === null || data.improves === undefined) return "unmeasured";
  return data.improves ? "improves" : "worsens";
}

/** A raised Sharpe ratio reads well, a lower one warns; nothing measured stays neutral. */
export function convictionTone(verdict: ConvictionVerdict): Tone {
  if (verdict === "improves") return "good";
  if (verdict === "worsens") return "warning";
  return "neutral";
}

/** The three barriers in the order they are drawn, with how many signals each closed. */
export function outcomes(labels: BarrierLabels): { key: "targets" | "stops" | "timeouts"; count: number; share: number | null }[] {
  const share = (count: number) => (labels.labelled > 0 ? count / labels.labelled : null);
  return (["targets", "stops", "timeouts"] as const).map((key) => ({ key, count: labels[key], share: share(labels[key]) }));
}

/** Signals that were not labelled, whatever the reason: no volatility yet, none, or past the data. */
export function unlabelled(labels: BarrierLabels): number {
  return labels.warming + labels.flat + labels.unresolved;
}

/** The sizes in figures: signals taken and skipped, and the mean and median size of those taken. */
export function sizeSummary(fractions: number[]): { taken: number; skipped: number; mean: number | null; median: number | null } {
  const taken = fractions.filter((fraction) => Number.isFinite(fraction) && fraction > 0).sort((a, b) => a - b);
  const middle = Math.floor(taken.length / 2);
  const median = taken.length === 0 ? null : taken.length % 2 === 1 ? (taken[middle] ?? null) : ((taken[middle - 1] ?? 0) + (taken[middle] ?? 0)) / 2;
  const mean = taken.length === 0 ? null : taken.reduce((total, fraction) => total + fraction, 0) / taken.length;
  return { taken: taken.length, skipped: fractions.length - taken.length, mean, median };
}

/**
 * Ten equal bins of the fractions the conviction gave the signals it took, from 0 to
 * ``max``: a signal it skipped (a size of 0) is counted apart, not drawn as a bar at zero.
 */
export function sizeBins(fractions: number[], max = 1): { lower: number; upper: number; count: number }[] {
  const taken = fractions.filter((fraction) => Number.isFinite(fraction) && fraction > 0);
  if (taken.length === 0) return [];
  const width = max / 10;
  const bins = Array.from({ length: 10 }, (_, i) => ({ lower: i * width, upper: (i + 1) * width, count: 0 }));
  for (const fraction of taken) {
    const bin = bins[Math.min(9, Math.floor(fraction / width))];
    if (bin) bin.count += 1;
  }
  return bins;
}
