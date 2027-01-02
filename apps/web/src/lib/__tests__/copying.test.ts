import { describe, expect, it } from "vitest";

import { copyRequest, EXAMPLE_TRADES, gapSteps, lastEarningDelay, leftOut, parseTrades, type Copy } from "@/lib/util/copying";

const delay = (d: number, total_return: number): Copy["delays"][number] => ({ delay: d, total_return, sharpe: null, max_drawdown: 0, trades: 1, costs: 0 });

describe("parseTrades", () => {
  it("reads the example, with a later publication when there is one", () => {
    const { trades, problems } = parseTrades(EXAMPLE_TRADES);
    expect(problems).toEqual([]);
    expect(trades).toHaveLength(3);
    expect(trades[0]).toEqual({ executed_at: "2024-03-04T10:15:00+01:00", published_at: null, side: "buy", quantity: 100, price: 4.1 });
    expect(trades[1]?.published_at).toBe("2024-05-15T18:00:00+02:00");
  });

  it("reads semicolons with a decimal comma, Spanish sides and a space before the time", () => {
    const { trades, problems } = parseTrades("2024-03-04 10:15Z; compra; 1,5; 4,10");
    expect(problems).toEqual([]);
    expect(trades).toEqual([{ executed_at: "2024-03-04T10:15Z", published_at: null, side: "buy", quantity: 1.5, price: 4.1 }]);
  });

  it("says which line cannot be read and why, instead of guessing", () => {
    const text = [
      "# a comment",
      "",
      "2024-03-04T10:15:00, buy, 1, 4", // no time zone
      "2024-03-04T10:15:00Z, hold, 1, 4",
      "2024-03-04T10:15:00Z, buy, -1, 4",
      "2024-03-04T10:15:00Z, buy, 1, 0",
      "2024-03-04T10:15:00Z, buy, 1",
      "2024-03-04T10:15:00Z, sell, 1, 4, 2024-03-03T10:15:00Z", // published before it happened
      "2024-03-04T10:15:00Z, sell, 1, 4, 2024-03-05T10:15:00Z",
    ].join("\n");
    const { trades, problems } = parseTrades(text);
    expect(problems).toEqual([
      { line: 3, problem: "timezone" },
      { line: 4, problem: "side" },
      { line: 5, problem: "quantity" },
      { line: 6, problem: "price" },
      { line: 7, problem: "fields" },
      { line: 8, problem: "published" },
    ]);
    expect(trades).toHaveLength(1);
  });
});

describe("copyRequest", () => {
  const form = { symbol: " san.mc ", leader: " ", source: "", trades: EXAMPLE_TRADES, delays: 3, start: "", end: "2024-12-31" };

  it("sends the trades when every line reads", () => {
    const request = copyRequest(form);
    expect(request).toMatchObject({ symbol: "SAN.MC", leader: "—", source: "manual", delays: 3, start: null, end: "2024-12-31" });
    expect(request?.trades).toHaveLength(3);
  });

  it("sends nothing while a line cannot be read, or without a trade", () => {
    expect(copyRequest({ ...form, trades: `${EXAMPLE_TRADES}\nnonsense` })).toBeNull();
    expect(copyRequest({ ...form, trades: "# nothing" })).toBeNull();
  });
});

describe("gapSteps", () => {
  const data = { leader_return: 0.3, frictionless_return: 0.2, copy_return: 0.15, delays: [delay(0, 0.15), delay(1, 0.1), delay(3, -0.05)] };

  it("goes from the leader to the copy, each step with what it took", () => {
    const steps = gapSteps(data, 3);
    expect(steps.map((s) => s.step)).toEqual(["leader", "bars", "costs", "delay"]);
    expect(steps.map((s) => s.value)).toEqual([0.3, 0.2, 0.15, -0.05]);
    expect(steps[0]?.taken).toBeNull();
    expect(steps[1]?.taken).toBeCloseTo(0.1);
    expect(steps[2]?.taken).toBeCloseTo(0.05);
    expect(steps[3]?.taken).toBeCloseTo(0.2);
    // the steps add up: the leader minus every step is where the copy ends
    expect(0.3 - steps.slice(1).reduce((sum, s) => sum + (s.taken ?? 0), 0)).toBeCloseTo(-0.05);
  });

  it("has no delay step without delay, and nothing without a leader's return", () => {
    expect(gapSteps(data, 0).map((s) => s.step)).toEqual(["leader", "bars", "costs"]);
    expect(gapSteps({ ...data, leader_return: null }, 3)).toEqual([]);
  });
});

describe("lastEarningDelay", () => {
  it("is the last delay before the copy stops earning", () => {
    expect(lastEarningDelay([delay(0, 0.1), delay(1, 0.02), delay(2, -0.01), delay(3, 0.01)])).toBe(1);
    expect(lastEarningDelay([delay(0, 0.1), delay(1, 0.02)])).toBe(1);
    expect(lastEarningDelay([delay(0, 0), delay(1, 0.02)])).toBeNull();
  });
});

describe("leftOut", () => {
  it("lists only the reasons that happened, and an unchecked range is not a count", () => {
    expect(leftOut({ outside: 2, uncopied: 0, unmatched_sales: 1, off_range: null })).toEqual([
      { reason: "outside", count: 2 },
      { reason: "unmatched", count: 1 },
    ]);
    expect(leftOut({ outside: 0, uncopied: 0, unmatched_sales: 0, off_range: 3 })).toEqual([{ reason: "offRange", count: 3 }]);
  });
});
