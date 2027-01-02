"use client";

import { useMemo } from "react";

import { TimeSeriesChart } from "@/components/charts/charts";
import { AgainstItsBacktest, Figure, GateDetail, VerdictSummary } from "@/components/analysis/incubation";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { incubatedLabel, incubatedStrategy, memberRows, PORTFOLIO_INCUBATION_NOTE, portfolioNotStarted, valuePoints, type PortfolioIncubationVerdict } from "@/lib/util/portfolioIncubation";

const header = "px-4 py-2.5 text-right font-medium";

/** The portfolio's value per unit of capital on the sessions shared by every market. */
function Value({ data }: { data: PortfolioIncubationVerdict }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const points = useMemo(() => valuePoints(data), [data]);
  const lines = useMemo(() => [{ name: t("portfolioIncubation.valueLine"), color: tokens.text, points }], [t, tokens.text, points]);
  const first = points[0];
  const last = points.at(-1);
  return (
    <Card title={t("portfolioIncubation.value")} subtitle={t("portfolioIncubation.valueNote")}>
      {points.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">{t("portfolioIncubation.valueEmpty")}</p>
      ) : (
        <div className="flex flex-col gap-4">
          <TimeSeriesChart label={t("portfolioIncubation.value")} format={(value) => fmt.number(value, 3)} reference={1} lines={lines} height={260} />
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-4">
            <Figure label={t("portfolioIncubation.fig.first")} value={fmt.date(first?.time ?? null)} />
            <Figure label={t("portfolioIncubation.fig.last")} value={fmt.date(last?.time ?? null)} />
            <Figure label={t("portfolioIncubation.fig.end")} value={fmt.number(last?.value ?? null, 3)} note={PORTFOLIO_INCUBATION_NOTE} />
            <Figure label={t("portfolioIncubation.fig.totalReturn")} value={fmt.signedPercent(data.total_return ?? null, 2)} note={PORTFOLIO_INCUBATION_NOTE} />
          </dl>
        </div>
      )}
    </Card>
  );
}

/** What each member did alone with its share of the capital: the gate judges the portfolio. */
function Members({ data }: { data: PortfolioIncubationVerdict }) {
  const { t, fmt } = useI18n();
  const name = (classic: string) => t(`backtest.strategy.${classic}` as MessageKey);
  const rows = memberRows(data);
  return (
    <Card title={t("portfolioIncubation.members")} subtitle={t("portfolioIncubation.membersNote")} padded={false}>
      {/* Relative: a hidden header stays inside the scroll, not past the page. */}
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[760px] text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">{t("portfolioIncubation.col.member")}</th>
              <th className={header}>{t("portfolioIncubation.col.weight")}</th>
              <th className={header}>{t("portfolioIncubation.col.trades")}</th>
              <th className={header}>{t("portfolioIncubation.col.realized")}</th>
              <th className={header}>{t("portfolioIncubation.col.return")}</th>
              <th className={header}>{t("portfolioIncubation.col.observations")}</th>
              <th className={header}>{t("portfolioIncubation.col.lastBar")}</th>
              <th className="px-4 py-2.5 font-medium">{t("portfolioIncubation.col.decay")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ member, record, firstDecay }) => (
              <tr key={`${member.symbol}-${member.frequency}-${member.definition_hash}`} className="border-b hairline last:border-0">
                <td className="whitespace-nowrap px-4 py-2.5 text-text">
                  <span className="font-mono font-medium">{member.symbol}</span>
                  <span className="block text-xs text-text-2">{incubatedStrategy(member, name)}</span>
                </td>
                <td className="px-4 py-2.5 text-right tabular text-text">{fmt.percent(member.weight, 1)}</td>
                <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(record.trades, 0)}</td>
                <td className="whitespace-nowrap px-4 py-2.5 text-right tabular text-text">{record.currency ? fmt.money(record.realized_pnl, record.currency) : fmt.number(record.realized_pnl, 2)}</td>
                <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(record.total_return ?? null, 2)}</td>
                <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(record.observations, 0)}</td>
                <td className="whitespace-nowrap px-4 py-2.5 text-right tabular text-text-2">{fmt.date(record.last_bar ?? null)}</td>
                <td className="px-4 py-2.5">
                  {record.decayed_at ? (
                    <span className="flex items-center gap-2">
                      <span className="tabular text-text">{fill(t("incubation.value.decayed"), { date: fmt.date(record.decayed_at) })}</span>
                      {firstDecay ? <Badge tone="critical">{t("portfolioIncubation.firstDecay")}</Badge> : null}
                    </span>
                  ) : (
                    <span className="text-text-2">{t("incubation.value.notDecayed")}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/**
 * The verdict of a portfolio in incubation (ADR-0090): the gate of a strategy on the sum of
 * its members, each trading its share alone from the moment the server stamped, on the
 * sessions on which every market traded; then its value and what each member did.
 */
export function PortfolioIncubationResult({ data }: { data: PortfolioIncubationVerdict }) {
  const { t, fmt } = useI18n();
  const { portfolio } = data;
  const name = (classic: string) => t(`backtest.strategy.${classic}` as MessageKey);
  const members = portfolio.members.map((member) => `${incubatedLabel(member, name)} (${fmt.percent(member.weight, 0)})`).join(" + ");
  const record = portfolioNotStarted(data)
    ? t("portfolioIncubation.notStarted")
    : fill(t("portfolioIncubation.asOf"), { judged: fmt.dateTime(data.judged_at), last: fmt.date(data.last_session ?? null) });

  return (
    <div className="flex flex-col gap-6">
      <VerdictSummary
        data={data}
        title={t("portfolioIncubation.verdict")}
        subtitle={[members, fill(t("incubation.fixedOn"), { when: fmt.dateTime(portfolio.fixed_at) })].join(" · ")}
        record={record}
        decayed="portfolioIncubation.explain.decayed"
        how={PORTFOLIO_INCUBATION_NOTE}
      />
      <GateDetail
        data={data}
        policy={portfolio.policy}
        note={data.currency ? undefined : t("portfolioIncubation.mixedCurrencies")}
        more={
          <>
            <Figure label={t("portfolioIncubation.fig.sessions")} value={fmt.number(data.sessions, 0)} note={PORTFOLIO_INCUBATION_NOTE} />
            <Figure label={t("portfolioIncubation.fig.totalReturn")} value={fmt.signedPercent(data.total_return ?? null, 2)} note={PORTFOLIO_INCUBATION_NOTE} />
            <Figure label={t("portfolioIncubation.fig.year")} value={fmt.number(data.periods_per_year, 0)} note={PORTFOLIO_INCUBATION_NOTE} />
          </>
        }
      />
      <AgainstItsBacktest data={data} holding={t("portfolioIncubation.holding")} explain={t("portfolioIncubation.compareExplain")} />
      <Value data={data} />
      <Members data={data} />
    </div>
  );
}
