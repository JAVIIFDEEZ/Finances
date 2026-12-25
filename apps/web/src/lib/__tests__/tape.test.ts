import { describe, expect, it } from "vitest";

import {
  chosenThreshold,
  clockTime,
  deltaValues,
  largeMarks,
  largestPrints,
  markDirection,
  quoteOf,
  startsWithWindow,
  thresholdQuery,
  thresholdsFor,
  vwapLines,
  type Tape,
  type TapeBar,
  type TapePrint,
} from "@/lib/util/tape";

/** SYNTHETIC bars and prints: shapes of the API's answer, not market data. */
function bar(time: string, vwap: number | null, sigma: number | null, delta: number | null = 1): TapeBar {
  return { time, open: 100, high: 101, low: 99, close: 100, volume: 10, trades: 5, delta, vwap, sigma };
}

function print(time: string, notional: number, buy: boolean | null): TapePrint {
  return { time, buy, price: 100, quantity: notional / 100, notional, trades: 1 };
}

const BARS = [bar("2026-03-02T09:00:00Z", 100, 2), bar("2026-03-02T09:01:00Z", 101, null, null), bar("2026-03-02T09:03:00Z", 102, 1)];

describe("thresholds", () => {
  it("offers a value in dollars only to a pair quoted in them", () => {
    expect(quoteOf("BTC/USDT")).toBe("USDT");
    expect(quoteOf("BTC-USD")).toBeNull();
    expect(thresholdsFor("BTC/USDT")).toEqual(["p99", "p999", "usd100k"]);
    expect(thresholdsFor("ETH/BTC")).toEqual(["p99", "p999"]);
    expect(chosenThreshold(thresholdsFor("ETH/BTC"), "usd100k")).toBe("p99");
    expect(chosenThreshold(thresholdsFor("BTC/USDT"), "usd100k")).toBe("usd100k");
  });

  it("asks a percentile or a value, never both", () => {
    expect(thresholdQuery("p99")).toEqual({ percentile: 99 });
    expect(thresholdQuery("p999")).toEqual({ percentile: 99.9 });
    expect(thresholdQuery("usd100k")).toEqual({ min_notional: 100_000 });
  });
});

describe("vwapLines", () => {
  it("draws the bands at one and two deviations and leaves a gap where one is unknown", () => {
    const lines = vwapLines(BARS);

    expect(lines.vwap.get("2026-03-02T09:00:00Z")).toBe(100);
    expect(lines.bands.map((band) => band.k)).toEqual([1, 2]);
    expect(lines.bands[1]?.upper.get("2026-03-02T09:00:00Z")).toBe(104);
    expect(lines.bands[0]?.lower.get("2026-03-02T09:03:00Z")).toBe(101);
    expect(lines.bands[0]?.upper.get("2026-03-02T09:01:00Z")).toBeNull();
    expect(deltaValues(BARS).get("2026-03-02T09:01:00Z")).toBeNull();
  });
});

describe("largeMarks", () => {
  it("gathers the large prints on their bar, one mark per bar, in time order", () => {
    const prints = [
      print("2026-03-02T09:03:10.500Z", 300, false),
      print("2026-03-02T09:00:05.000Z", 500, true),
      print("2026-03-02T09:00:59.999Z", 200, false),
      print("2026-03-02T09:02:00.000Z", 900, true), // a minute without a bar: no mark
    ];

    const marks = largeMarks(prints, BARS, 1);

    expect(marks).toEqual([
      { time: "2026-03-02T09:00:00Z", count: 2, bought: 500, sold: 200, net: 300 },
      { time: "2026-03-02T09:03:00Z", count: 1, bought: 0, sold: 300, net: -300 },
    ]);
    expect(marks.map(markDirection)).toEqual(["bullish", "bearish"]);
  });

  it("has no direction when the venue does not say who was the aggressor", () => {
    const marks = largeMarks([print("2026-03-02T09:00:05Z", 500, null)], BARS, 1);

    expect(marks[0]?.net).toBeNull();
    expect(marks.map(markDirection)).toEqual(["neutral"]);
  });

  it("finds the bar of a print at coarser bars too", () => {
    const fives = [bar("2026-03-02T09:00:00Z", 100, 1), bar("2026-03-02T09:05:00Z", 100, 1)];

    expect(largeMarks([print("2026-03-02T09:07:59Z", 100, true)], fives, 5).map((mark) => mark.time)).toEqual(["2026-03-02T09:05:00Z"]);
  });
});

describe("prints", () => {
  it("lists the largest first and writes their time of day in UTC", () => {
    const prints = [print("2026-03-02T09:00:02Z", 100, true), print("2026-03-02T09:00:01Z", 300, false), print("2026-03-02T09:00:00Z", 100, true)];

    expect(largestPrints(prints, 2).map((item) => item.time)).toEqual(["2026-03-02T09:00:01Z", "2026-03-02T09:00:00Z"]);
    expect(clockTime("2026-03-02T14:02:03.123Z")).toBe("14:02:03");
    expect(clockTime("not a time")).toBe("not a time");
  });

  it("says whether the VWAP started with the window", () => {
    const tape = { start: "2026-03-02T09:00:00Z", vwap: { since: "2026-03-02T09:00:00Z" } } as Tape;

    expect(startsWithWindow(tape)).toBe(true);
    expect(startsWithWindow({ ...tape, vwap: { ...tape.vwap, since: "2026-03-02T00:00:00Z" } } as Tape)).toBe(false);
    expect(startsWithWindow({ ...tape, vwap: { ...tape.vwap, since: null } } as Tape)).toBe(false);
  });
});
