/**
 * A strategy as data (ADR-0050), read aloud: each block's conditions in a compact notation
 * (`RSI(14) < 30`, `SMA(20) ↗ SMA(50)`) joined as the block joins them, then its barriers, its
 * sizing and its regime. The notation is the same in both languages; the words around it come
 * from the reader's texts.
 */

import type { Schemas } from "@/lib/api/client";
import type { Formatter } from "@/lib/i18n/format";
import { fill, type MessageKey } from "@/lib/i18n/messages";

export type Strategy = Schemas["StrategyIn"];
type Block = Schemas["BlockIn"];
type Condition = Block["conditions"][number];
type Parameters = Record<string, number> | undefined;

type Translate = (key: MessageKey) => string;

/** A figure as the strategy states it: whole numbers bare, others with two decimals. */
function figure(value: number, fmt: Formatter): string {
  return fmt.number(value, Number.isInteger(value) ? 0 : 2);
}

/**
 * An indicator with its parameters, in the order the strategy gives them: `BB(20, 2.5)`. Where
 * the decimal mark is a comma they are separated by semicolons, `BB(20; 2,5)`, so that a
 * parameter never reads as two.
 */
function called(name: string, params: Parameters, fmt: Formatter): string {
  const values = Object.values(params ?? {});
  const separator = fmt.number(0.5, 1).includes(",") ? "; " : ", ";
  return values.length === 0 ? name : `${name}(${values.map((v) => figure(v, fmt)).join(separator)})`;
}

/** One condition: `RSI(14) < 30`, `SMA(20) ↗ SMA(50)`, `no (PRICE > SMA(200))`. */
export function conditionText(condition: Condition, t: Translate, fmt: Formatter): string {
  const text = (() => {
    switch (condition.type) {
      case "threshold":
        return `${called(condition.indicator, condition.params, fmt)} ${condition.op === "gt" ? ">" : "<"} ${figure(condition.threshold, fmt)}`;
      case "cross":
        return `${called(condition.a.indicator, condition.a.params, fmt)} ${condition.op === "cross_above" ? "↗" : "↘"} ${called(condition.b.indicator, condition.b.params, fmt)}`;
      case "compare":
        return `${called(condition.a.indicator, condition.a.params, fmt)} ${condition.op === "above" ? ">" : "<"} ${called(condition.b.indicator, condition.b.params, fmt)}`;
      case "slope":
        return `${called(condition.indicator, condition.params, fmt)} ${condition.op === "rising" ? "↑" : "↓"} ${condition.bars === 1 ? t("strategy.previousBar") : fill(t("strategy.bars"), { bars: condition.bars })}`;
      case "pattern": {
        const lookback = condition.lookback ?? 1;
        const name = called(condition.pattern, condition.params, fmt);
        return lookback > 1 ? `${name} ${fill(t("strategy.lookback"), { bars: lookback })}` : name;
      }
    }
  })();
  return "negate" in condition && condition.negate ? `${t("strategy.not")} (${text})` : text;
}

/** A block: its conditions joined by `y`, `o` or at least `k` of them. */
export function blockText(block: Block, t: Translate, fmt: Formatter): string {
  const conditions = block.conditions.map((condition) => conditionText(condition, t, fmt));
  switch (block.combine ?? "AND") {
    case "AND":
      return conditions.join(` ${t("strategy.and")} `);
    case "OR":
      return conditions.join(` ${t("strategy.or")} `);
    case "K_OF_N":
      return `${fill(t("strategy.kOfN"), { k: block.k ?? "—", n: conditions.length })}: ${conditions.join("; ")}`;
  }
}

/** What closes a position before its signal does: `stop 5 %`, `objetivo 2×ATR`… */
function riskText(risk: NonNullable<Strategy["risk"]>, t: Translate, fmt: Formatter): string[] {
  const parts: string[] = [];
  if (risk.stop_loss_pct != null) parts.push(fill(t("strategy.stop"), { value: fmt.percent(risk.stop_loss_pct, 1) }));
  if (risk.atr_stop_mult != null) parts.push(fill(t("strategy.stop"), { value: `${figure(risk.atr_stop_mult, fmt)}×ATR` }));
  if (risk.take_profit_pct != null) parts.push(fill(t("strategy.target"), { value: fmt.percent(risk.take_profit_pct, 1) }));
  if (risk.atr_target_mult != null) parts.push(fill(t("strategy.target"), { value: `${figure(risk.atr_target_mult, fmt)}×ATR` }));
  if (risk.trailing_stop_pct != null) parts.push(fill(t("strategy.trailing"), { value: fmt.percent(risk.trailing_stop_pct, 1) }));
  if (risk.max_bars != null) parts.push(risk.max_bars === 1 ? t("strategy.oneBar") : fill(t("strategy.maxBars"), { bars: risk.max_bars }));
  return parts;
}

/** How large a position is, when it is not all the equity. */
function sizingText(sizing: NonNullable<Strategy["sizing"]>, t: Translate, fmt: Formatter): string | null {
  if (sizing.mode === "fraction" && sizing.fraction != null) return fill(t("strategy.fraction"), { value: fmt.percent(sizing.fraction, 0) });
  if (sizing.mode === "risk" && sizing.risk_pct != null) return fill(t("strategy.risk"), { value: fmt.percent(sizing.risk_pct, 1) });
  return null;
}

/** The strategy, line by line: `[label, text]` for each block, its barriers, sizing and regime. */
export function describeStrategy(strategy: Strategy, t: Translate, fmt: Formatter): [string, string][] {
  const direction = strategy.direction ?? "long";
  const side = direction === "short" ? "short" : "long";
  const rows: [string, string][] = [
    [t(`strategy.entry.${side}`), blockText(strategy.entry, t, fmt)],
    [t(`strategy.exit.${side}`), blockText(strategy.exit, t, fmt)],
  ];
  if (direction === "both" && strategy.short_entry && strategy.short_exit) {
    rows.push([t("strategy.entry.short"), blockText(strategy.short_entry, t, fmt)]);
    rows.push([t("strategy.exit.short"), blockText(strategy.short_exit, t, fmt)]);
  }
  const barriers = strategy.risk ? riskText(strategy.risk, t, fmt) : [];
  if (barriers.length > 0) rows.push([t("strategy.barriers"), barriers.join(" · ")]);
  const sizing = strategy.sizing ? sizingText(strategy.sizing, t, fmt) : null;
  if (sizing) rows.push([t("strategy.sizing"), sizing]);
  if (strategy.regime) rows.push([t("strategy.regime"), `ADX(14) ≥ ${figure(strategy.regime.adx_min, fmt)}`]);
  return rows;
}
