"use client";

import Link from "next/link";
import { useMemo, type ReactNode } from "react";

import { IntervalChart, TimeSeriesChart, type IntervalRow } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Card, Stat } from "@/components/ui";
import { fill, isMessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { correctedAway, diversifyingPair, letterOf as letter, pairLabel as pairName, pairVerdict, type ComparedStrategy, type Comparison, type StrategyPair } from "@/lib/util/comparison";
import { noteHref } from "@/lib/util/methodology";

const NOTED = "underline decoration-dotted underline-offset-2 hover:text-accent";

/** A figure's name, linked to the note that says how it is computed (ADR-0057). */
function Noted({ note, children }: { note: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className={NOTED}>
      {children}
    </Link>
  );
}

/**
 * Strategies compared on the same bars (ADR-0080): who leads, if anyone; each strategy's
 * equity and figures with their interval; and every pair, its correlation and the difference
 * of their Sharpe ratios with its interval, its p-value and the one corrected by Holm.
 */
export function ComparisonResult({ data }: { data: Comparison }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const strategyName = (strategy: ComparedStrategy) => {
    const key = `backtest.strategy.${strategy.name ?? ""}`;
    if (strategy.name && isMessageKey(key)) return t(key);
    return strategy.name ?? strategy.definition_hash.slice(0, 12);
  };
  const label = (index: number) => {
    const strategy = data.strategies[index];
    return strategy ? `${letter(index)} · ${strategyName(strategy)}` : letter(index);
  };
  const level = fmt.percent(data.level, 0);
  const confidence = fmt.percent(data.pairs.find((pair) => pair.difference)?.difference?.confidence ?? 0.95, 0);
  const ratio = (value: number | null | undefined) => (value == null ? "—" : fmt.number(value, 2));
  const percent = (value: number | null | undefined) => (value == null ? "—" : fmt.percent(value, 1));
  const probability = (value: number | null | undefined) => (value == null ? "—" : value < 0.001 ? `< ${fmt.number(0.001, 3)}` : fmt.number(value, 3));
  const money = useMemo(() => (v: number) => fmt.money(v, data.currency), [fmt, data.currency]);
  const lines = useMemo(
    () =>
      data.strategies.map((strategy, index) => ({
        name: letter(index),
        color: seriesColor(tokens, index),
        points: strategy.equity,
      })),
    [data.strategies, tokens],
  );
  const rows = useMemo<IntervalRow[]>(
    () =>
      data.pairs.flatMap((pair) =>
        pair.difference ? [{ name: pairName(pair), point: pair.difference.point, low: pair.difference.low, high: pair.difference.high, holds: pair.significant }] : [],
      ),
    [data.pairs],
  );
  const leader = data.leader;
  const told = data.pairs.filter((pair) => pair.significant).length;
  const away = correctedAway(data.pairs);
  const diversifying = diversifyingPair(data);
  const period = fill(t("compare.period"), { start: fmt.date(data.start), end: fmt.date(data.end) });
  const header = "px-4 py-2.5 text-right font-medium";
  const verdict = (pair: StrategyPair) => {
    const said = pairVerdict(pair);
    if (said === "first" || said === "second") return fill(t("compare.verdict.better"), { name: letter(said === "first" ? pair.first : pair.second) });
    return t(said === "tie" ? "compare.verdict.tie" : "compare.verdict.untested");
  };

  return (
    <div className="flex flex-col gap-6">
      <Card title={t("compare.verdict")} subtitle={`${data.symbol} · ${period}`}>
        <div className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 xl:grid-cols-4">
          <Stat
            label={t("compare.leader")}
            value={leader == null ? t("compare.noLeader") : label(leader)}
            detail={leader == null ? t("compare.noLeaderDetail") : t("compare.leaderDetail")}
          />
          <Stat
            label={t("compare.distinguished")}
            value={fill(t("compare.distinguishedValue"), { n: fmt.number(told, 0), total: fmt.number(data.pairs.length, 0) })}
            detail={fill(t("compare.distinguishedDetail"), { level })}
          />
          <Stat
            label={t("compare.diversifying")}
            value={diversifying ? `${letter(diversifying.first)} · ${letter(diversifying.second)}` : "—"}
            detail={diversifying ? fill(t("compare.diversifyingDetail"), { correlation: ratio(diversifying.correlation) }) : undefined}
          />
          <Stat label={t("compare.bars")} value={fmt.number(data.bars, 0)} detail={t("compare.barsDetail")} />
        </div>
        <div className="mt-4 flex flex-col gap-1.5 text-[13px] text-text-2">
          {away.length > 0 ? (
            <p role="note" className="rounded-md bg-[color-mix(in_srgb,var(--warning)_18%,transparent)] px-3 py-2 leading-relaxed text-text">
              {fill(t(away.length === 1 ? "compare.correctedAway.one" : "compare.correctedAway.other"), { pairs: away.map(pairName).join(", "), level })}
            </p>
          ) : null}
          {data.untested > 0 ? <p>{fill(t(data.untested === 1 ? "compare.untested.one" : "compare.untested.other"), { n: fmt.number(data.untested, 0) })}</p> : null}
          <p>
            <Noted note="holm_correction">{t("compare.howTo")}</Noted>
          </p>
        </div>
      </Card>

      <Card title={t("compare.equity")} subtitle={t("compare.equityNote")}>
        <TimeSeriesChart lines={lines} format={money} label={t("compare.equity")} />
      </Card>

      <Card title={t("compare.strategies")}>
        <div className="-mx-4 overflow-x-auto border-y hairline">
          <table className="w-full min-w-[680px] text-[13px]">
            <caption className="sr-only">{t("compare.strategies")}</caption>
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">{t("compare.col.strategy")}</th>
                <th className={header}>
                  <Noted note="equity">{t("compare.col.return")}</Noted>
                </th>
                <th className={header}>
                  <Noted note="sharpe_interval">{fill(t("compare.col.sharpe"), { level: fmt.percent(data.strategies[0]?.significance.confidence ?? 0.95, 0) })}</Noted>
                </th>
                <th className={header}>
                  <Noted note="probabilistic_sharpe">{t("compare.col.psr")}</Noted>
                </th>
                <th className={header}>
                  <Noted note="drawdown">{t("compare.col.drawdown")}</Noted>
                </th>
                <th className={header}>
                  <Noted note="trade_statistics">{t("compare.col.trades")}</Noted>
                </th>
                <th className={header}>
                  <Noted note="exposure">{t("compare.col.exposure")}</Noted>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.strategies.map((strategy, index) => {
                const { sharpe, low, high, psr } = strategy.significance;
                return (
                  <tr key={strategy.definition_hash} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 text-text">
                      <span className="inline-flex items-center gap-2">
                        <span aria-hidden className="inline-block h-0.5 w-3 rounded-full" style={{ backgroundColor: seriesColor(tokens, index) }} />
                        <span className="font-medium">{label(index)}</span>
                      </span>
                      {leader === index ? <span className="ml-2 text-xs text-text-2">{t("compare.leads")}</span> : null}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{percent(strategy.total_return)}</td>
                    <td className="px-4 py-2.5 text-right tabular">
                      <span className="block text-text">{ratio(sharpe)}</span>
                      <span className="block whitespace-nowrap text-xs text-text-2">{low == null || high == null ? "—" : `${ratio(low)} – ${ratio(high)}`}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{percent(psr)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{percent(strategy.max_drawdown)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(strategy.trades, 0)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{percent(strategy.exposure)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title={t("compare.pairs")} subtitle={fill(t("compare.pairsNote"), { confidence })}>
        <div className="flex flex-col gap-5">
          {rows.length > 0 ? <IntervalChart rows={rows} format={(v) => fmt.number(v, 2)} label={t("compare.chart")} color={tokens.series[0] ?? tokens.text} /> : null}
          <div className="-mx-4 overflow-x-auto border-y hairline">
            <table className="w-full min-w-[680px] text-[13px]">
              <caption className="sr-only">{t("compare.pairs")}</caption>
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("compare.col.pair")}</th>
                  <th className={header}>
                    <Noted note="strategy_comparison">{t("compare.col.correlation")}</Noted>
                  </th>
                  <th className={header}>
                    <Noted note="sharpe_difference">{fill(t("compare.col.difference"), { confidence })}</Noted>
                  </th>
                  <th className={header}>{t("compare.col.p")}</th>
                  <th className={header}>
                    <Noted note="holm_correction">{t("compare.col.adjusted")}</Noted>
                  </th>
                  <th className={header}>{t("compare.col.verdict")}</th>
                </tr>
              </thead>
              <tbody>
                {data.pairs.map((pair) => {
                  const difference = pair.difference;
                  return (
                    <tr key={`${pair.first}-${pair.second}`} className="border-b hairline last:border-0">
                      <td className="px-4 py-2.5 font-medium text-text">{pairName(pair)}</td>
                      <td className="px-4 py-2.5 text-right tabular text-text-2">{ratio(pair.correlation)}</td>
                      <td className="px-4 py-2.5 text-right tabular">
                        <span className="block text-text">{ratio(difference?.point)}</span>
                        <span className="block whitespace-nowrap text-xs text-text-2">{difference ? `${ratio(difference.low)} – ${ratio(difference.high)}` : "—"}</span>
                      </td>
                      <td className="px-4 py-2.5 text-right tabular text-text-2">{probability(difference?.p_value)}</td>
                      <td className="px-4 py-2.5 text-right tabular text-text">{probability(pair.adjusted_p)}</td>
                      <td className={pair.significant ? "px-4 py-2.5 text-right font-medium text-text" : "px-4 py-2.5 text-right text-text-2"}>{verdict(pair)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </Card>
    </div>
  );
}
