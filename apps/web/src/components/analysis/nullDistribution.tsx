"use client";

import { useMemo } from "react";

import { HistogramChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { fill } from "@/lib/i18n/messages";
import { nullBins, percentileRank, quantile } from "@/lib/util/nullDistribution";

/** A permutation test as the API returns it, for a strategy or for the holdout's family. */
export interface NullTest {
  observed?: number | null;
  p_value?: number | null;
  percentile?: number | null;
  permutations: number;
  untraded: number;
  null: number[];
}

/**
 * Where a strategy lands in its null distribution (ADR-0053): the Sharpe ratio of each shuffle
 * of its history as a histogram with the strategy's own marked on it, said in words, and the
 * figures under it. A strategy that never traded has nothing to compare.
 */
export function NullDistribution({ test, label, height = 220 }: { test: NullTest; label: string; height?: number }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const bins = useMemo(() => nullBins(test.null, test.observed), [test.null, test.observed]);
  if (test.observed == null || test.percentile == null) return <p className="text-[13px] text-muted">{t("null.untested")}</p>;

  const rank = fmt.number(percentileRank(test.percentile), 0);
  const figures: [string, string][] = [
    [t("null.observed"), fmt.number(test.observed, 2)],
    [t("null.percentile"), rank],
    [t("null.pValue"), fmt.number(test.p_value ?? null, 3)],
    [t("null.median"), fmt.number(quantile(test.null, 0.5), 2)],
    [t("null.p95"), fmt.number(quantile(test.null, 0.95), 2)],
    [t("null.untraded"), fmt.number(test.untraded, 0)],
  ];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-[13px] leading-relaxed text-text">
        {fill(t("null.reading"), {
          beaten: fmt.number(Math.round(test.percentile * test.permutations), 0),
          permutations: fmt.number(test.permutations, 0),
          percentile: rank,
        })}
        {test.untraded > 0 ? ` ${fill(t("null.untradedNote"), { untraded: fmt.number(test.untraded, 0) })}` : ""}
      </p>
      {bins.length > 0 ? (
        <HistogramChart
          label={label}
          bins={bins}
          format={(value) => fmt.number(value, 2)}
          markers={[{ value: test.observed, name: t("null.strategy"), color: tokens.series[1] ?? tokens.text }]}
          height={height}
        />
      ) : null}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3">
        {figures.map(([name, value]) => (
          <div key={name}>
            <dt className="text-xs text-muted">{name}</dt>
            <dd className="tabular text-[13px] text-text">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
