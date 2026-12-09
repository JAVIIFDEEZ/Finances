"use client";

import { LuckChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import type { Schemas } from "@/lib/api/client";
import { fill } from "@/lib/i18n/messages";

type Deflated = Schemas["DeflatedOut"];

/**
 * What the luck of a search explains (ADR-0053): the best Sharpe ratio `n` trials without edge
 * are expected to show, against `n`, with the strategy at its own number of trials, said in
 * words, and the deflated Sharpe's figures under it. Annualised as the backtest's Sharpe.
 */
export function LuckOfTheSearch({ deflated, label, height = 220 }: { deflated: Deflated | null | undefined; label: string; height?: number }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  if (!deflated) return <p className="text-[13px] text-muted">{t("luck.unmeasured")}</p>;

  const above = deflated.annualised_sharpe > deflated.annualised_threshold;
  const figures: [string, string][] = [
    [t("luck.sharpe"), fmt.number(deflated.annualised_sharpe, 2)],
    [fill(t("luck.threshold"), { trials: fmt.number(deflated.trials, 0) }), fmt.number(deflated.annualised_threshold, 2)],
    [t("luck.dsr"), fmt.number(deflated.dsr, 2)],
    [t("luck.trials"), fmt.number(deflated.trials, 0)],
    [t("luck.sampled"), fmt.number(deflated.sampled, 0)],
  ];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-[13px] leading-relaxed text-text">
        {fill(t(above ? "luck.above" : "luck.below"), {
          sharpe: fmt.number(deflated.annualised_sharpe, 2),
          threshold: fmt.number(deflated.annualised_threshold, 2),
          trials: fmt.number(deflated.trials, 0),
        })}
      </p>
      <LuckChart
        label={label}
        curve={deflated.curve}
        curveName={t("luck.curve")}
        points={[{ name: t("null.strategy"), trials: deflated.trials, sharpe: deflated.annualised_sharpe, color: tokens.series[1] ?? tokens.text }]}
        format={(value) => fmt.number(value, 2)}
        trialsName={t("luck.trials")}
        height={height}
      />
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
