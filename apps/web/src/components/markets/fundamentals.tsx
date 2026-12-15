"use client";

/**
 * An issuer's accounts (ADR-0082): its last figures and ratios, how they evolved and every
 * statement as reported, each period dated by when it became public. The ratios come from
 * the API; their names lead to their notes of the methodology (ADR-0057).
 */

import Link from "next/link";
import { useMemo, useState } from "react";

import { TimeSeriesChart, type TimeLine } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Card, ProblemAlert, Refreshing, Segmented, Skeleton, Stat, StatGrid } from "@/components/ui";
import { isNotFound, useFundamentals } from "@/lib/api/queries";
import { fill } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import {
  amountText,
  CHART_GROUPS,
  chartIsMultiple,
  chartLines,
  lastPeriod,
  newestFirst,
  RATIO_GROUPS,
  ratioText,
  statementRows,
  type ChartGroup,
  type FiscalPeriod,
  type Fundamentals,
} from "@/lib/util/fundamentals";
import { noteHref } from "@/lib/util/methodology";

type Period = Fundamentals["period"];

/** A figure's name that leads to its note of the methodology. */
function Explained({ note, children }: { note: string; children: string }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}

/** The header of a table of periods: each period's end, newest first. */
function PeriodHeads({ periods, first }: { periods: readonly FiscalPeriod[]; first: string }) {
  const { fmt } = useI18n();
  return (
    <thead className="text-xs text-text-2">
      <tr className="border-b hairline">
        <th scope="col" className="sticky left-0 bg-surface px-4 py-2 text-left font-medium">
          {first}
        </th>
        {periods.map((period) => (
          <th key={period.end} scope="col" className="px-3 py-2 text-right font-medium whitespace-nowrap">
            {fmt.monthYear(period.end)}
          </th>
        ))}
      </tr>
    </thead>
  );
}

function RatiosTable({ data, periods }: { data: Fundamentals; periods: readonly FiscalPeriod[] }) {
  const { t, fmt } = useI18n();
  return (
    <div className="-mx-4 overflow-x-auto border-y hairline">
      <table className="w-full min-w-[560px] text-[13px]">
        <caption className="sr-only">{t("fundamentals.ratios")}</caption>
        <PeriodHeads periods={periods} first={t("fundamentals.ratios")} />
        {RATIO_GROUPS.map((group) => (
          <tbody key={group.group} className="tabular">
            <tr className="border-b hairline bg-surface-2">
              <th scope="colgroup" colSpan={periods.length + 1} className="px-4 py-1.5 text-left text-xs font-medium text-text-2">
                <Explained note={group.note}>{t(`ratioGroup.${group.group}`)}</Explained>
              </th>
            </tr>
            {group.ratios.map((key) => (
              <tr key={key} className="border-b hairline last:border-0">
                <th scope="row" className="sticky left-0 bg-surface px-4 py-1.5 text-left font-normal text-text-2">
                  {t(`ratio.${key}`)}
                </th>
                {periods.map((period) => (
                  <td key={period.end} className="px-3 py-1.5 text-right text-text">
                    {ratioText(key, period.ratios[key], fmt, data.currency)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

function StatementsTable({ data, periods }: { data: Fundamentals; periods: readonly FiscalPeriod[] }) {
  const { t, fmt } = useI18n();
  const groups = statementRows(data, periods);
  return (
    <div className="-mx-4 overflow-x-auto border-y hairline">
      <table className="w-full min-w-[560px] text-[13px]">
        <caption className="sr-only">{t("fundamentals.statements")}</caption>
        <PeriodHeads periods={periods} first={t("fundamentals.col.item")} />
        <tbody className="tabular">
          <tr className="border-b hairline">
            <th scope="row" className="sticky left-0 bg-surface px-4 py-1.5 text-left font-normal text-text-2">
              <Explained note="statement_publication">{t("fundamentals.published")}</Explained>
            </th>
            {periods.map((period) => (
              <td key={period.end} className="px-3 py-1.5 text-right">
                <span className="block whitespace-nowrap text-text">{fmt.date(period.published)}</span>
                <span className="block whitespace-nowrap text-xs text-muted">{t(`fundamentals.basis.${period.publication}`)}</span>
              </td>
            ))}
          </tr>
        </tbody>
        {groups.map((group) => (
          <tbody key={group.statement} className="tabular">
            <tr className="border-b hairline bg-surface-2">
              <th scope="colgroup" colSpan={periods.length + 1} className="px-4 py-1.5 text-left text-xs font-medium text-text-2">
                {t(`statement.${group.statement}`)}
              </th>
            </tr>
            {group.rows.map((row) => (
              <tr key={row.item} className="border-b hairline last:border-0">
                <th scope="row" className="sticky left-0 bg-surface px-4 py-1.5 text-left font-normal text-text-2">
                  {t(`item.${row.item}`)}
                </th>
                {row.values.map((value, index) => (
                  <td key={periods[index]?.end ?? index} className="px-3 py-1.5 text-right text-text">
                    {amountText(value, fmt)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

function RatiosChart({ data }: { data: Fundamentals }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const [group, setGroup] = useState<ChartGroup>("margins");
  const multiple = chartIsMultiple(group);
  const lines = useMemo<TimeLine[]>(
    () =>
      chartLines(data, group).map((line) => ({
        name: t(`ratio.${line.key}`),
        color: seriesColor(tokens, line.slot),
        points: line.points,
      })),
    [data, group, t, tokens],
  );
  const format = useMemo(() => (multiple ? (v: number) => `${fmt.number(v, 1)}×` : (v: number) => fmt.percent(v, 0)), [multiple, fmt]);
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <Segmented
        label={t("fundamentals.chart")}
        value={group}
        onChange={setGroup}
        options={CHART_GROUPS.map((value) => ({ value, label: t(`ratioGroup.${value}`) }))}
      />
      {lines.length > 0 ? (
        <TimeSeriesChart height={220} label={t("fundamentals.chart")} format={format} lines={lines} reference={multiple ? undefined : 0} />
      ) : (
        <p className="text-[13px] text-text-2">{t("fundamentals.chartNone")}</p>
      )}
    </div>
  );
}

function FundamentalsBody({ data }: { data: Fundamentals }) {
  const { t, fmt } = useI18n();
  const last = lastPeriod(data);
  const periods = useMemo(() => newestFirst(data.periods), [data.periods]);
  if (last === null) return <p className="text-[13px] text-text-2">{t("fundamentals.none")}</p>;
  const ratio = (key: Parameters<typeof ratioText>[0]) => ratioText(key, last.ratios[key], fmt, data.currency);
  return (
    <div className="flex flex-col gap-5">
      <p className="text-[13px] text-text-2">
        {fill(t("fundamentals.last"), {
          end: fmt.date(last.end),
          published: fmt.date(last.published),
          basis: t(`fundamentals.basis.${last.publication}`),
        })}{" "}
        <Explained note="statement_publication">{t("fundamentals.howDated")}</Explained>
      </p>
      <StatGrid>
        <Stat label={t("item.revenue")} value={amountText(last.figures.revenue, fmt)} detail={data.currency} />
        <Stat label={t("ratio.revenue_growth")} value={ratio("revenue_growth")} />
        <Stat label={t("ratio.net_margin")} value={ratio("net_margin")} />
        <Stat label={t("ratio.roe")} value={ratio("roe")} />
        <Stat label={t("ratio.net_debt_to_ebitda")} value={ratio("net_debt_to_ebitda")} />
        <Stat label={t("ratio.free_cash_flow_margin")} value={ratio("free_cash_flow_margin")} />
      </StatGrid>
      <RatiosChart data={data} />
      {data.period === "quarterly" ? <p className="text-xs text-muted">{t("fundamentals.ttm")}</p> : null}
      {data.split_adjusted ? (
        <p className="text-xs text-muted">
          {t("fundamentals.splitAdjusted")} <Explained note="share_splits">{t("methodology.link")}</Explained>
        </p>
      ) : null}
      <section aria-label={t("fundamentals.ratios")} className="flex flex-col gap-2">
        <h3 className="text-[13px] font-semibold text-text">{t("fundamentals.ratios")}</h3>
        <RatiosTable data={data} periods={periods} />
      </section>
      <section aria-label={t("fundamentals.statements")} className="flex flex-col gap-2">
        <h3 className="text-[13px] font-semibold text-text">{t("fundamentals.statements")}</h3>
        <p className="text-xs text-muted">{fill(t("fundamentals.amounts"), { currency: data.currency })}</p>
        <StatementsTable data={data} periods={periods} />
      </section>
    </div>
  );
}

/** The accounts of ``symbol``'s issuer, yearly or quarterly (only shares have them). */
export function FundamentalsCard({ symbol }: { symbol: string }) {
  const { t } = useI18n();
  const [period, setPeriod] = useState<Period>("annual");
  const query = useFundamentals(symbol, period);
  const data = query.data;
  return (
    <Card
      title={t("fundamentals.title")}
      subtitle={data ? fill(t("fundamentals.subtitle"), { currency: data.currency, provider: data.source.provider }) : t("fundamentals.note")}
      actions={
        <Segmented
          label={t("fundamentals.period")}
          value={period}
          onChange={setPeriod}
          options={[
            { value: "annual", label: t("fundamentals.annual") },
            { value: "quarterly", label: t("fundamentals.quarterly") },
          ]}
        />
      }
    >
      {query.isLoading ? (
        <Skeleton className="h-[320px]" />
      ) : query.isError && isNotFound(query.error) ? (
        <p className="text-[13px] text-text-2">{t("fundamentals.none")}</p>
      ) : query.isError ? (
        <ProblemAlert error={query.error} onRetry={() => void query.refetch()} />
      ) : data ? (
        <Refreshing active={query.isFetching}>
          <FundamentalsBody data={data} />
        </Refreshing>
      ) : null}
    </Card>
  );
}
