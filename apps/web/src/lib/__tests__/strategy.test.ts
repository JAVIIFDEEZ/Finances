import { describe, expect, it } from "vitest";

import { formatter } from "@/lib/i18n/format";
import { MESSAGES, type MessageKey } from "@/lib/i18n/messages";
import { blockText, conditionText, describeStrategy, type Strategy } from "@/lib/util/strategy";

const fmt = formatter("es");
const t = (key: MessageKey) => MESSAGES.es[key];

type Condition = Strategy["entry"]["conditions"][number];

describe("strategy", () => {
  it("writes each kind of condition in the notation of both languages", () => {
    const conditions: Condition[] = [
      { type: "threshold", indicator: "RSI", params: { period: 14 }, op: "lt", threshold: 30 },
      { type: "cross", a: { indicator: "SMA", params: { period: 20 } }, b: { indicator: "SMA", params: { period: 50 } }, op: "cross_above" },
      { type: "compare", a: { indicator: "PRICE" }, b: { indicator: "BB_UPPER", params: { period: 20, std: 2.5 } }, op: "below" },
      { type: "slope", indicator: "EMA", params: { period: 10 }, op: "falling", bars: 3 },
      { type: "pattern", pattern: "SWEEP_LOW", lookback: 3 },
      { type: "pattern", pattern: "ENGULFING_BULL" },
    ];

    expect(conditions.map((c) => conditionText(c, t, fmt))).toEqual([
      "RSI(14) < 30",
      "SMA(20) ↗ SMA(50)",
      "PRICE < BB_UPPER(20; 2,50)",
      "EMA(10) ↓ desde hace 3 velas",
      "SWEEP_LOW (últimas 3 velas)",
      "ENGULFING_BULL",
    ]);
    expect(conditionText(conditions[2]!, (key) => MESSAGES.en[key], formatter("en"))).toBe("PRICE < BB_UPPER(20, 2.50)");
  });

  it("says when a condition is negated", () => {
    const negated: Condition = { type: "compare", a: { indicator: "PRICE" }, b: { indicator: "SMA", params: { period: 200 } }, op: "above", negate: true };

    expect(conditionText(negated, t, fmt)).toBe("no (PRICE > SMA(200))");
  });

  it("joins a block's conditions as the block joins them", () => {
    const rsi: Condition = { type: "threshold", indicator: "RSI", params: { period: 14 }, op: "gt", threshold: 70 };
    const rising: Condition = { type: "slope", indicator: "PRICE", op: "rising", bars: 1 };

    expect([
      blockText({ conditions: [rsi, rising] }, t, fmt),
      blockText({ combine: "OR", conditions: [rsi, rising] }, t, fmt),
      blockText({ combine: "K_OF_N", k: 2, conditions: [rsi, rising, rising] }, t, fmt),
    ]).toEqual([
      "RSI(14) > 70 y PRICE ↑ frente a la vela anterior",
      "RSI(14) > 70 o PRICE ↑ frente a la vela anterior",
      "al menos 2 de 3: RSI(14) > 70; PRICE ↑ frente a la vela anterior; PRICE ↑ frente a la vela anterior",
    ]);
  });

  it("lists both sides of a strategy that trades both, with its barriers, size and regime", () => {
    const up: Condition = { type: "slope", indicator: "PRICE", op: "rising", bars: 2 };
    const down: Condition = { type: "slope", indicator: "PRICE", op: "falling", bars: 2 };
    const strategy: Strategy = {
      entry: { conditions: [up] },
      exit: { conditions: [down] },
      direction: "both",
      short_entry: { conditions: [down] },
      short_exit: { conditions: [up] },
      risk: { stop_loss_pct: 0.05, atr_target_mult: 2, max_bars: 20 },
      sizing: { mode: "fraction", fraction: 0.5 },
      regime: { adx_min: 25 },
    };

    expect(describeStrategy(strategy, t, fmt).map(([label]) => label)).toEqual(["Entrada", "Salida", "Entrada en corto", "Salida del corto", "Barreras", "Tamaño", "Régimen"]);
    expect(Object.fromEntries(describeStrategy(strategy, t, fmt)).Barreras).toBe("stop 5,0 % · objetivo 2×ATR · como mucho 20 velas");
    expect(Object.fromEntries(describeStrategy(strategy, t, fmt))["Régimen"]).toBe("ADX(14) ≥ 25");
  });

  it("names a short strategy's blocks as the short side's, and leaves out what it does not set", () => {
    const flat: Condition = { type: "slope", indicator: "PRICE", op: "rising", bars: 1 };
    const rows = describeStrategy({ entry: { conditions: [flat] }, exit: { conditions: [flat] }, direction: "short", sizing: { mode: "full" } }, t, fmt);

    expect(rows).toEqual([
      ["Entrada en corto", "PRICE ↑ frente a la vela anterior"],
      ["Salida del corto", "PRICE ↑ frente a la vela anterior"],
    ]);
  });
});
