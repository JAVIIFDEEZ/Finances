"use client";

/**
 * An issuer's valuation (ADR-0083): its multiples on the last session and over the window,
 * each session reading only the accounts that were public before it, and where the last one
 * stands in its own history. The multiples and percentiles come from the API; their names
 * lead to their notes of the methodology (ADR-0057).
 */

import Link from "next/link";
import { useMemo, useState } from "react";

import { TimeSeriesChart, type TimeLine } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Card, Field, Input, ProblemAlert, Refreshing, Segmented, Select, Skeleton, Stat, StatGrid } from "@/components/ui";
import { isNotFound, useValuation } from "@/lib/api/queries";
import { fill } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { noteHref } from "@/lib/util/methodology";
import {
  CHART_MULTIPLES,
  historyPoints,
  isDrawable,
  isYield,
  MULTIPLE_GROUPS,
  multipleText,
  noteOf,
  percentileText,
  reading,
  sessionsWithValue,
  splitText,
  WINDOWS,
  type MultipleKey,
  type Valuation,
  type Window,
} from "@/lib/util/valuation";

/** The multiples shown first: the ones a reader looks for. */
const HEADLINE: readonly MultipleKey[] = ["price_to_earnings", "ev_to_ebitda", "price_to_book", "free_cash_flow_yield", "dividend_yield", "market_cap"];

/** A figure's name that leads to its note of the methodology. */
function Explained({ note, children }: { note: string; children: string }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}

function MultipleChart({ data }: { data: Valuation }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const [key, setKey] = useState<MultipleKey>("price_to_earnings");
  const drawable = isDrawable(data, key);
  const lines = useMemo<TimeLine[]>(
    () => (drawable ? [{ name: t(`multiple.${key}`), color: seriesColor(tokens, 0), points: historyPoints(data, key) }] : []),
    [data, drawable, key, t, tokens],
  );
  const format = useMemo(() => (isYield(key) ? (v: number) => fmt.percent(v, 1) : (v: number) => `${fmt.number(v, 1)}×`), [key, fmt]);
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <label className="flex flex-wrap items-center gap-2 text-[13px] text-text-2">
        {t("valuation.chart")}
        <Select value={key} onChange={(event) => setKey(event.target.value as MultipleKey)} className="w-auto">
          {CHART_MULTIPLES.map((value) => (
            <option key={value} value={value}>
              {t(`multiple.${value}`)}
            </option>
          ))}
        </Select>
      </label>
      {lines.length > 0 ? (
        <TimeSeriesChart height={220} label={t("valuation.chart")} format={format} lines={lines} />
      ) : (
        <p className="text-[13px] text-text-2">{t("valuation.chartNone")}</p>
      )}
      <p className="text-xs text-muted">
        <Explained note={noteOf(key)}>{fill(t("valuation.chartNote"), { multiple: t(`multiple.${key}`) })}</Explained>
      </p>
    </div>
  );
}

function MultiplesTable({ data }: { data: Valuation }) {
  const { t, fmt } = useI18n();
  return (
    <div className="-mx-4 overflow-x-auto border-y hairline">
      <table className="w-full min-w-[480px] text-[13px]">
        <caption className="sr-only">{t("valuation.table")}</caption>
        <thead className="text-xs text-text-2">
          <tr className="border-b hairline">
            <th scope="col" className="sticky left-0 bg-surface px-4 py-2 text-left font-medium">
              {t("valuation.col.multiple")}
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              {t("valuation.col.last")}
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              {t("valuation.col.percentile")}
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              {t("valuation.col.sessions")}
            </th>
            <th scope="col" className="px-3 py-2 text-left font-medium">
              {t("valuation.col.reading")}
            </th>
          </tr>
        </thead>
        {MULTIPLE_GROUPS.map((group) => (
          <tbody key={group.group} className="tabular">
            <tr className="border-b hairline bg-surface-2">
              <th scope="colgroup" colSpan={5} className="px-4 py-1.5 text-left text-xs font-medium text-text-2">
                <Explained note={group.note}>{t(`valuation.group.${group.group}`)}</Explained>
              </th>
            </tr>
            {group.multiples.map((key) => {
              const read = reading(key, data.percentiles[key]);
              return (
                <tr key={key} className="border-b hairline last:border-0">
                  <th scope="row" className="sticky left-0 bg-surface px-4 py-1.5 text-left font-normal text-text-2">
                    {t(`multiple.${key}`)}
                  </th>
                  <td className="px-3 py-1.5 text-right text-text">{multipleText(key, data.latest.multiples[key], fmt, data.currency)}</td>
                  <td className="px-3 py-1.5 text-right text-text">{percentileText(data.percentiles[key], fmt)}</td>
                  <td className="px-3 py-1.5 text-right text-text-2">{fmt.number(sessionsWithValue(data, key), 0)}</td>
                  <td className="px-3 py-1.5 text-left text-text-2">{read === null ? "—" : t(`valuation.read.${read}`)}</td>
                </tr>
              );
            })}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/** Shares each unit traded may stand for: what the source does not say, and the reader can. */
const MAX_SHARES_PER_UNIT = 1000;

/**
 * How accounts in another currency were converted (ADR-0084), and the ratio of a depositary
 * receipt, which the reader gives: the source does not publish it.
 */
function Conversion({ data, units, onUnits }: { data: Valuation; units: number; onUnits: (value: number) => void }) {
  const { t, fmt } = useI18n();
  const [draft, setDraft] = useState(String(units));
  const conversion = data.conversion;
  if (!conversion) return null;
  const commit = (text: string) => {
    setDraft(text);
    const value = Number(text);
    if (Number.isFinite(value) && value > 0 && value <= MAX_SHARES_PER_UNIT) onUnits(value);
  };
  return (
    <div className="flex flex-col gap-3 rounded-md border hairline bg-surface-2 p-3 text-[13px] text-text-2">
      <p>
        {fill(t("valuation.converted"), {
          reporting: data.reporting_currency,
          currency: data.currency,
          pair: conversion.pair,
          provider: conversion.source.provider,
          rate: data.latest.fx_rate == null ? "—" : fmt.number(data.latest.fx_rate, 4),
        })}{" "}
        <Explained note="valuation_currency">{t("methodology.link")}</Explained>
      </p>
      <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_200px]">
        <p className="text-xs text-muted">{t("valuation.depositary")}</p>
        <Field label={t("valuation.sharesPerUnit")} htmlFor="valuation-units">
          <Input id="valuation-units" type="number" min={0} max={MAX_SHARES_PER_UNIT} step="any" value={draft} onChange={(event) => commit(event.target.value)} className="tabular" />
        </Field>
      </div>
    </div>
  );
}

function ValuationBody({ data, units, onUnits }: { data: Valuation; units: number; onUnits: (value: number) => void }) {
  const { t, fmt } = useI18n();
  const latest = data.latest;
  return (
    <div className="flex flex-col gap-5">
      <p className="text-[13px] text-text-2">
        {latest.period_end && latest.published && latest.publication
          ? fill(t("valuation.last"), {
              day: fmt.date(latest.day),
              end: fmt.date(latest.period_end),
              published: fmt.date(latest.published),
              basis: t(`fundamentals.basis.${latest.publication}`),
            })
          : fill(t("valuation.noPeriod"), { day: fmt.date(latest.day) })}{" "}
        <Explained note="valuation_multiples">{t("valuation.howRead")}</Explained>
      </p>
      <Conversion data={data} units={units} onUnits={onUnits} />
      <StatGrid>
        {HEADLINE.map((key) => (
          <Stat
            key={key}
            label={t(`multiple.${key}`)}
            value={multipleText(key, latest.multiples[key], fmt, data.currency)}
            detail={fill(t("valuation.percentileDetail"), { p: percentileText(data.percentiles[key], fmt), n: fmt.number(sessionsWithValue(data, key), 0) })}
          />
        ))}
      </StatGrid>
      <MultipleChart data={data} />
      <section aria-label={t("valuation.table")} className="flex flex-col gap-2">
        <h3 className="text-[13px] font-semibold text-text">{t("valuation.table")}</h3>
        <MultiplesTable data={data} />
        <p className="text-xs text-muted">
          {t("valuation.percentileNote")} <Explained note="valuation_percentile">{t("valuation.percentileLink")}</Explained>
        </p>
        <p className="text-xs text-muted">
          {data.splits.length > 0
            ? fill(t("valuation.splits"), {
                list: data.splits.map((split) => fill(t("valuation.splitOn"), { ratio: splitText(split.ratio, fmt), day: fmt.date(split.ex_day) })).join(", "),
              })
            : t("valuation.noSplits")}{" "}
          <Explained note="share_splits">{t("methodology.link")}</Explained>
        </p>
      </section>
    </div>
  );
}

/** The valuation of ``symbol``'s issuer over a window of years (only shares have one). */
export function ValuationCard({ symbol }: { symbol: string }) {
  const { t } = useI18n();
  const [years, setYears] = useState<Window>(5);
  const [units, setUnits] = useState(1);
  const query = useValuation(symbol, years, units);
  const data = query.data;
  return (
    <Card
      title={t("valuation.title")}
      subtitle={data ? fill(t("valuation.subtitle"), { currency: data.currency, provider: data.source.provider }) : t("valuation.note")}
      actions={
        <Segmented
          label={t("valuation.window")}
          value={String(years) as `${Window}`}
          onChange={(value) => setYears(Number(value) as Window)}
          options={WINDOWS.map((value) => ({ value: String(value) as `${Window}`, label: fill(t("valuation.years"), { years: value }) }))}
        />
      }
    >
      {query.isLoading ? (
        <Skeleton className="h-[320px]" />
      ) : query.isError && isNotFound(query.error) ? (
        <p className="text-[13px] text-text-2">{t("valuation.none")}</p>
      ) : query.isError ? (
        <ProblemAlert error={query.error} onRetry={() => void query.refetch()} />
      ) : data ? (
        <Refreshing active={query.isFetching}>
          <ValuationBody data={data} units={units} onUnits={setUnits} />
        </Refreshing>
      ) : null}
    </Card>
  );
}
