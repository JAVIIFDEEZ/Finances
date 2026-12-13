"use client";

import { useMemo } from "react";

import { HistogramChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Stat } from "@/components/ui";
import { fill } from "@/lib/i18n/messages";
import { nullView, type Permutation } from "@/lib/util/robustness";

/**
 * A strategy against its null (ADR-0053): the best Sharpe ratio of each shuffle of its
 * history, with its own marked, and the share of them it beats. A shuffle without trades is
 * counted as earning nothing but has no ratio to draw.
 */
export function NullDistribution({ permutation }: { permutation: Permutation }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const view = useMemo(() => nullView(permutation), [permutation]);
  if (!view) return <p className="text-[13px] text-text-2">{t("null.none")}</p>;
  const sharpe = (value: number) => fmt.number(value, 2);
  const rivals = permutation.rivals ?? 0;
  const family = rivals > 0 ? fill(t("null.family"), { count: fmt.number(rivals + 1, 0), rivals: fmt.number(rivals, 0) }) : t("null.alone");
  const untraded = permutation.untraded > 0 ? ` · ${fill(t("null.untraded"), { untraded: fmt.number(permutation.untraded, 0) })}` : "";
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-3">
        <Stat
          label={t("null.percentile")}
          value={fmt.percent(view.percentile, 0)}
          detail={fill(t("null.beats"), { beaten: fmt.number(view.beaten, 0), permutations: fmt.number(permutation.permutations, 0) })}
        />
        <Stat label={t("null.pValue")} value={fmt.number(permutation.p_value ?? null, 3)} />
        <Stat label={t("null.shuffles")} value={fmt.number(permutation.permutations, 0)} detail={`${family}${untraded}`} />
      </div>
      <HistogramChart
        label={t("null.chart")}
        bins={view.bins}
        format={sharpe}
        markers={[{ value: view.observed, name: t("null.marker"), color: tokens.series[1] ?? tokens.text }]}
      />
    </div>
  );
}
