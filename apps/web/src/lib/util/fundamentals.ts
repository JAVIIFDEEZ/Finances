/**
 * Presentation of an issuer's statements (ADR-0082): which statement each figure belongs to,
 * how the ratios are grouped, worded and drawn. Pure functions: the API sends the figures as
 * reported and the ratios already computed; nothing is recomputed or filled here.
 */

import type { Schemas } from "@/lib/api/client";
import type { Formatter } from "@/lib/i18n/format";

export type Fundamentals = Schemas["FundamentalsOut"];
export type FiscalPeriod = Schemas["FiscalPeriodOut"];
export type LineItem = Fundamentals["items"][number];
export type RatioKey = keyof Schemas["RatiosOut"];
export type StatementKind = "income" | "balance" | "cash_flow" | "other";

/** The figures of each statement, in the order an analyst reads them (as the domain does). */
export const STATEMENTS: readonly { statement: Exclude<StatementKind, "other">; items: readonly LineItem[] }[] = [
  {
    statement: "income",
    items: ["revenue", "gross_profit", "operating_income", "ebit", "depreciation", "interest_expense", "pretax_income", "tax_provision", "net_income"],
  },
  {
    statement: "balance",
    items: ["total_assets", "total_liabilities", "total_equity", "total_debt", "cash", "current_assets", "current_liabilities", "shares_outstanding"],
  },
  { statement: "cash_flow", items: ["operating_cash_flow", "capital_expenditure", "free_cash_flow", "dividends_paid", "buybacks"] },
];

export type RatioGroup = "margins" | "returns" | "leverage" | "cash" | "per_share" | "growth";

/** The ratios by family, each with the key of its note in the methodology (ADR-0057). */
export const RATIO_GROUPS: readonly { group: RatioGroup; note: string; ratios: readonly RatioKey[] }[] = [
  { group: "margins", note: "margins", ratios: ["gross_margin", "operating_margin", "net_margin"] },
  { group: "returns", note: "returns_on_capital", ratios: ["roe", "roa", "asset_turnover", "equity_multiplier"] },
  { group: "leverage", note: "leverage", ratios: ["debt_to_equity", "net_debt_to_ebitda", "interest_coverage"] },
  { group: "cash", note: "cash_and_liquidity", ratios: ["free_cash_flow_margin", "cash_conversion", "payout", "current_ratio", "effective_tax_rate"] },
  { group: "per_share", note: "earnings_per_share", ratios: ["earnings_per_share"] },
  { group: "growth", note: "fundamental_growth", ratios: ["revenue_growth", "net_income_growth", "eps_growth"] },
];

export type ChartGroup = "margins" | "returns" | "growth" | "leverage";

/**
 * What each chart draws: ratios of one unit only (one axis), so a multiple never shares a
 * scale with a percentage. A line keeps its colour by its place here, whatever is missing.
 */
export const CHARTS: Readonly<Record<ChartGroup, readonly RatioKey[]>> = {
  margins: ["gross_margin", "operating_margin", "net_margin", "free_cash_flow_margin"],
  returns: ["roe", "roa"],
  growth: ["revenue_growth", "net_income_growth", "eps_growth"],
  leverage: ["debt_to_equity", "net_debt_to_ebitda"],
};

export const CHART_GROUPS: readonly ChartGroup[] = ["margins", "returns", "growth", "leverage"];

/** Ratios that are a number of times (``2,15×``), not a share. */
const MULTIPLES: ReadonlySet<RatioKey> = new Set(["asset_turnover", "equity_multiplier", "debt_to_equity", "net_debt_to_ebitda", "interest_coverage", "current_ratio", "cash_conversion"]);

/** Ratios that are a change, shown with their sign. */
const CHANGES: ReadonlySet<RatioKey> = new Set(["revenue_growth", "net_income_growth", "eps_growth"]);

/** Whether a chart's ratios are multiples (the rest are percentages). */
export function chartIsMultiple(group: ChartGroup): boolean {
  return CHARTS[group].every((key) => MULTIPLES.has(key));
}

/** A ratio as text: a percentage, a multiple or, for EPS, an amount. Never ``NaN``: «—». */
export function ratioText(key: RatioKey, value: number | null | undefined, fmt: Formatter, currency: string): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (key === "earnings_per_share") return fmt.money(value, currency, 2);
  if (MULTIPLES.has(key)) return `${fmt.number(value, 2)}×`;
  return CHANGES.has(key) ? fmt.signedPercent(value, 1) : fmt.percent(value, 1);
}

/** A reported figure as text: amounts and share counts compact (``4,2 mil M``). */
export function amountText(value: number | null | undefined, fmt: Formatter): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return fmt.compact(value);
}

/** The periods with the most recent first: the one a reader looks for, visible on a phone. */
export function newestFirst(periods: readonly FiscalPeriod[]): FiscalPeriod[] {
  return [...periods].sort((a, b) => (a.end < b.end ? 1 : a.end > b.end ? -1 : 0));
}

export interface StatementRows {
  statement: StatementKind;
  rows: { item: LineItem; values: (number | null)[] }[];
}

/**
 * The figures the issuer reported, by statement, one value per period in ``periods``' order.
 * A figure the API knows and this list does not goes under «other», never dropped.
 */
export function statementRows(data: Fundamentals, periods: readonly FiscalPeriod[]): StatementRows[] {
  const reported = new Set<LineItem>(data.items);
  const row = (item: LineItem) => ({ item, values: periods.map((period) => period.figures[item] ?? null) });
  const known = new Set<LineItem>(STATEMENTS.flatMap((group) => group.items));
  const groups: StatementRows[] = STATEMENTS.map((group) => ({
    statement: group.statement,
    rows: group.items.filter((item) => reported.has(item)).map(row),
  }));
  groups.push({ statement: "other", rows: data.items.filter((item) => !known.has(item)).map(row) });
  return groups.filter((group) => group.rows.length > 0);
}

export interface ChartLine {
  key: RatioKey;
  /** Its place in the chart's list: the colour it keeps. */
  slot: number;
  points: { time: string; value: number | null }[];
}

/**
 * The lines of a chart, oldest period first. A ratio that is undefined in a period is a gap
 * (``null``), never a zero; a ratio undefined in every period is not drawn.
 */
export function chartLines(data: Fundamentals, group: ChartGroup): ChartLine[] {
  return CHARTS[group]
    .map((key, slot) => ({
      key,
      slot,
      points: data.periods.map((period) => {
        const value = period.ratios[key];
        return { time: period.end, value: value != null && Number.isFinite(value) ? value : null };
      }),
    }))
    .filter((line) => line.points.some((point) => point.value !== null));
}

/** The most recent period the API sent, if any. */
export function lastPeriod(data: Fundamentals): FiscalPeriod | null {
  return newestFirst(data.periods)[0] ?? null;
}
