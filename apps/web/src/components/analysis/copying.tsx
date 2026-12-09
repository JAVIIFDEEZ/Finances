"use client";

import Link from "next/link";
import { useMemo, type ReactNode } from "react";

import { GroupedBars, TimeSeriesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Card, Stat, StatGrid } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { gapSteps, lastEarningDelay, leftOut, type Copy } from "@/lib/util/copying";
import { noteHref } from "@/lib/util/methodology";

/** A figure's name, linked to the note that says how it is computed (ADR-0057). */
function Noted({ note, children }: { note: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}

/** A duration in the largest unit that keeps it readable: seconds, minutes, hours or days. */
function useDuration() {
  const { fmt, locale } = useI18n();
  return (seconds: number) => {
    const units = [
      ["day", 86_400],
      ["hour", 3_600],
      ["minute", 60],
    ] as const;
    for (const [unit, size] of units) {
      if (seconds >= size) return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "short", maximumFractionDigits: 1 }).format(seconds / size);
    }
    return new Intl.NumberFormat(locale, { style: "unit", unit: "second", unitDisplay: "short", maximumFractionDigits: 0 }).format(seconds) || fmt.number(seconds, 0);
  };
}

/**
 * What copying a leader would have earned (ADR-0062): the leader against the copy, where the
 * leader's result goes (the bars, the costs, the delay), the copy at each delay with its
 * figures, what could not be copied, and the copy's equity and positions.
 */
export function CopyResult({ data }: { data: Copy }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const duration = useDuration();
  const money = useMemo(() => (v: number) => fmt.money(v, data.currency), [fmt, data.currency]);
  const percent = useMemo(() => (v: number) => fmt.percent(v, 1), [fmt]);
  const signed = (v: number) => `${v > 0 ? "+" : ""}${fmt.percent(v, 2)}`;
  const longest = data.delays[data.delays.length - 1]?.delay ?? 0;
  const steps = gapSteps(data, longest);
  const earning = lastEarningDelay(data.delays);
  const left = leftOut(data);
  const bars = (count: number) => fill(t(count === 1 ? "copy.bars.one" : "copy.bars.other"), { count: fmt.number(count, 0) });
  const stepName = (step: (typeof steps)[number]["step"]) => (step === "delay" ? fill(t("copy.step.delay"), { bars: bars(longest) }) : t(`copy.step.${step}` as MessageKey));
  const shortName = (step: (typeof steps)[number]["step"]) => (step === "delay" ? fill(t("copy.short.delay"), { bars: bars(longest) }) : t(`copy.short.${step}` as MessageKey));
  const period = fill(t("copy.period"), { start: fmt.date(data.start), end: fmt.date(data.end) });

  return (
    <div className="flex flex-col gap-6">
      <Card title={t("copy.summary")} subtitle={`${data.leader} · ${data.symbol} · ${period}`}>
        <StatGrid>
          <Stat
            label={t("copy.leaderReturn")}
            value={fmt.percent(data.leader_return ?? null, 1)}
            detail={fill(t("copy.leaderDetail"), { trips: fmt.number(data.leader_trips, 0) })}
          />
          <Stat label={t("copy.copyReturn")} value={fmt.percent(data.copy_return, 1)} detail={t("copy.copyDetail")} />
          <Stat label={t("copy.buyAndHold")} value={fmt.percent(data.buy_and_hold, 1)} />
          <Stat label={t("copy.lag")} value={duration(data.median_lag_seconds)} detail={t("copy.lagDetail")} />
        </StatGrid>
        <p role="note" className="mt-4 rounded-md bg-[color-mix(in_srgb,var(--warning)_18%,transparent)] px-3 py-2 text-[13px] leading-relaxed text-text">
          {data.leader_return == null ? t("copy.noLeader") : t("copy.selection")}
        </p>
      </Card>

      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-2">
        <Card title={t("copy.gap")} subtitle={steps.length > 0 ? fill(t("copy.gapAt"), { bars: bars(longest) }) : undefined}>
          {steps.length === 0 ? (
            <p className="text-[13px] text-text-2">{t("copy.noLeader")}</p>
          ) : (
            <div className="flex flex-col gap-4">
              <GroupedBars
                label={t("copy.gap")}
                categories={steps.map((s) => shortName(s.step))}
                series={[{ name: t("copy.decaySeries"), color: seriesColor(tokens, 0), values: steps.map((s) => s.value) }]}
                format={percent}
              />
              <dl className="divide-y hairline text-[13px]">
                {steps.map((s) => (
                  <div key={s.step} className="flex items-baseline justify-between gap-4 py-2">
                    <dt className="text-text-2">
                      <Noted note={s.step === "leader" ? "copy_leader" : "copy_gap"}>{stepName(s.step)}</Noted>
                    </dt>
                    <dd className="tabular text-text">
                      {fmt.percent(s.value, 2)}
                      {s.taken === null ? null : <span className="ml-2 text-text-2">{fill(t("copy.taken"), { value: signed(-s.taken) })}</span>}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </Card>

        <Card title={t("copy.decay")} subtitle={earning === null ? t("copy.neverEarns") : earning === longest ? t("copy.alwaysEarns") : fill(t("copy.lastEarning"), { bars: bars(earning) })} padded={false}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] whitespace-nowrap text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("copy.delay")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Noted note="copy_gap">{t("copy.return")}</Noted>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Noted note="sharpe">{t("copy.sharpe")}</Noted>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Noted note="drawdown">{t("copy.drawdown")}</Noted>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("copy.tradesCount")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Noted note="costs">{t("copy.costs")}</Noted>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.delays.map((run) => (
                  <tr key={run.delay} className="border-b hairline last:border-0">
                    <td className="whitespace-nowrap px-4 py-2.5 tabular text-text">{bars(run.delay)}</td>
                    <td className={`px-4 py-2.5 text-right tabular ${run.total_return >= 0 ? "text-good-text" : "text-critical-text"}`}>{fmt.percent(run.total_return, 2)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(run.sharpe ?? null, 2)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.percent(run.max_drawdown, 1)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(run.trades, 0)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{money(run.costs)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]">
        <Card title={t("copy.equity")}>
          <TimeSeriesChart
            label={t("copy.equity")}
            format={money}
            reference={data.equity[0]?.value ?? undefined}
            lines={[{ name: data.symbol, color: seriesColor(tokens, 0), points: data.equity }]}
          />
        </Card>
        <Card title={t("copy.coverage")} subtitle={fill(t("copy.coverageOf"), { count: fmt.number(data.log_trades, 0) })} padded={false}>
          <div className="text-[13px]">
            {left.length === 0 ? (
              <p className="px-4 py-3 text-text-2">{t("copy.coverageAll")}</p>
            ) : (
              <dl className="divide-y hairline">
                {left.map((item) => (
                  <div key={item.reason} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
                    <dt className="text-text-2">
                      <Noted note="copy_coverage">{t(`copy.left.${item.reason}` as MessageKey)}</Noted>
                    </dt>
                    <dd className="tabular text-text">{fmt.number(item.count, 0)}</dd>
                  </div>
                ))}
              </dl>
            )}
            {data.off_range == null ? <p className="border-t hairline px-4 py-3 text-text-2">{t("copy.offRangeUnknown")}</p> : null}
          </div>
        </Card>
      </div>

      <Card title={t("copy.positions")} padded={false}>
        {data.copied.length === 0 ? (
          <p className="px-4 py-3 text-[13px] text-text-2">{t("copy.noPositions")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[420px] text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("copy.entry")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("copy.exit")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("copy.return")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("copy.costs")}</th>
                </tr>
              </thead>
              <tbody>
                {data.copied.map((trade) => (
                  <tr key={`${trade.entry_time}-${trade.exit_time}`} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 tabular text-text-2">{fmt.date(trade.entry_time)}</td>
                    <td className="px-4 py-2.5 tabular text-text-2">{fmt.date(trade.exit_time)}</td>
                    <td className={`px-4 py-2.5 text-right tabular ${trade.pnl >= 0 ? "text-good-text" : "text-critical-text"}`}>{fmt.percent(trade.trade_return, 2)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{money(trade.commission + trade.tax + trade.slippage)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
