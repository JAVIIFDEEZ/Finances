/**
 * A saved strategy's dossier (ADR-0088), as pure functions: where it lives, how its rules read,
 * how its curve is split into its stretches and how its holdout, measured again, compares with
 * what the registry kept. None of this changes what was kept.
 */

import type { Schemas } from "@/lib/api/client";

export type Dossier = Schemas["DossierOut"];
export type DossierPeriod = Schemas["DossierPeriodOut"];
export type Stretch = DossierPeriod["stretch"];
export type Evidence = Dossier["evidence"];
type Strategy = Schemas["StrategyIn"];
type Block = Schemas["BlockIn"];
type Condition = Block["conditions"][number];
type Leg = Schemas["LegIn"];
type Point = Dossier["equity"][number];

/** The stretches in the order they happened. */
export const STRETCHES = ["search", "holdout", "since"] as const satisfies readonly Stretch[];

/** How each judgement on the bars since the search is shown. */
export const EVIDENCE_TONE = {
  confirmed: "good",
  undecided: "warning",
  contradicted: "critical",
  unmeasured: "neutral",
} as const satisfies Record<Evidence, "good" | "warning" | "critical" | "neutral">;

/** The page of a saved strategy's dossier: its search and its definition's hash. */
export function dossierHref(strategy: { search_id: string; definition_hash: string }): string {
  const query = new URLSearchParams({ search: strategy.search_id, hash: strategy.definition_hash });
  return `/laboratory/dossier?${query.toString()}`;
}

const HASH = /^[0-9a-f]{12}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The search and hash a dossier's address names, or `null` if it names none that can exist. */
export function dossierOf(search: string | null, hash: string | null): { search: string; hash: string } | null {
  if (search === null || hash === null || !UUID.test(search) || !HASH.test(hash)) return null;
  return { search, hash };
}

function leg(value: Leg): string {
  const params = Object.entries(value.params ?? {}).sort(([a], [b]) => a.localeCompare(b));
  return params.length === 0 ? value.indicator : `${value.indicator}(${params.map(([key, number]) => `${key}=${number}`).join(", ")})`;
}

/** One condition in a compact notation that reads the same in both languages. */
export function conditionText(condition: Condition): string {
  let text: string;
  switch (condition.type) {
    case "threshold":
      text = `${leg(condition)} ${condition.op === "gt" ? ">" : "<"} ${condition.threshold}`;
      break;
    case "slope":
      text = `${leg(condition)} ${condition.op === "rising" ? "↑" : "↓"}${condition.bars}`;
      break;
    case "cross":
      return `${leg(condition.a)} ${condition.op === "cross_above" ? "⤴" : "⤵"} ${leg(condition.b)}`;
    case "compare":
      text = `${leg(condition.a)} ${condition.op === "above" ? ">" : "<"} ${leg(condition.b)}`;
      break;
    case "pattern": {
      const lookback = condition.lookback ? ` @${condition.lookback}` : "";
      text = `${leg({ indicator: condition.pattern, params: condition.params })}${lookback}`;
      break;
    }
  }
  return condition.negate ? `NOT ${text}` : text;
}

/** How a block joins its conditions: `AND`, `OR` or `k/N`. */
export function combineText(block: Block): string {
  if (block.combine === "K_OF_N") return `${block.k ?? 1}/${block.conditions.length}`;
  return block.combine ?? "AND";
}

export interface RuleBlock {
  side: "entry" | "exit" | "shortEntry" | "shortExit";
  combine: string;
  conditions: string[];
}

/** The blocks of a strategy that say when it opens and closes, in the order it reads them. */
export function strategyRules(strategy: Strategy): RuleBlock[] {
  const blocks: [RuleBlock["side"], Block | null | undefined][] = [
    ["entry", strategy.entry],
    ["exit", strategy.exit],
    ["shortEntry", strategy.short_entry],
    ["shortExit", strategy.short_exit],
  ];
  return blocks.flatMap(([side, block]) => (block ? [{ side, combine: combineText(block), conditions: block.conditions.map(conditionText) }] : []));
}

/** The curve of every bar split into its stretches, each joined to the last point of the one before. */
export function stretchLines(equity: readonly Point[], periods: readonly Pick<DossierPeriod, "stretch" | "start" | "end">[]): { stretch: Stretch; points: Point[] }[] {
  const lines: { stretch: Stretch; points: Point[] }[] = [];
  let previous: Point | undefined;
  for (const period of periods) {
    const points = equity.filter((point) => point.time >= period.start && point.time <= period.end);
    if (points.length === 0) continue;
    lines.push({ stretch: period.stretch, points: previous ? [previous, ...points] : points });
    previous = points.at(-1);
  }
  return lines;
}

export interface HoldoutRow {
  figure: "trades" | "sharpe" | "return";
  kept: number | null;
  measured: number | null;
  same: boolean;
}

const RELATIVE = 1e-9;

function same(a: number | null, b: number | null): boolean {
  if (a === null || b === null) return a === b;
  return Math.abs(a - b) <= RELATIVE * Math.max(1, Math.abs(a), Math.abs(b));
}

/** The holdout as the registry kept it beside the holdout measured again, figure by figure. */
export function holdoutRows(dossier: Pick<Dossier, "strategy" | "periods">): HoldoutRow[] {
  const measured = dossier.periods.find((period) => period.stretch === "holdout");
  const kept = dossier.strategy;
  const rows: [HoldoutRow["figure"], number | null, number | null][] = [
    ["trades", kept.holdout_trades, measured?.trades ?? null],
    ["sharpe", kept.holdout_sharpe ?? null, measured?.sharpe ?? null],
    ["return", kept.holdout_return, measured?.total_return ?? null],
  ];
  return rows.map(([figure, a, b]) => ({ figure, kept: a, measured: b, same: measured !== undefined && same(a, b) }));
}
