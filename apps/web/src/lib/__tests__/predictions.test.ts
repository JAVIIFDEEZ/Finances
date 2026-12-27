import { describe, expect, it } from "vitest";

import {
  DIRECTION_DEFAULTS,
  directionRequest,
  driftTone,
  followVerdict,
  formProblems,
  frequencyKey,
  outcomeTone,
  scoringTone,
  skillVerdict,
  symbolFilter,
  waiting,
  windowLines,
  type LiveHits,
} from "@/lib/util/predictions";

const hits = (rate: number, promised: number): LiveHits => ({
  calls: 10,
  hits: Math.round(rate * 10),
  rate,
  low: rate - 0.2,
  high: rate + 0.2,
  promised,
  gap: rate - promised,
  p_value: 0.3,
});

describe("predictions", () => {
  it("asks for a call on the latest bar: no end, and a start only if one was given", () => {
    expect(directionRequest(DIRECTION_DEFAULTS)).toEqual({ symbol: "BTC/USDT", frequency: "1d", horizon: 5, alpha: 0.1 });
    const asked = directionRequest({ ...DIRECTION_DEFAULTS, symbol: "  SAN.MC ", start: "2020-01-01" });
    expect(asked).toEqual({ symbol: "SAN.MC", frequency: "1d", horizon: 5, alpha: 0.1, start: "2020-01-01" });
    expect(asked).not.toHaveProperty("end");
  });

  it("names a call's bars in the reader's language, and keeps a code it does not offer as it came", () => {
    expect(frequencyKey("1w")).toBe("predictions.frequency.1w");
    expect(frequencyKey("1d")).toBe("predictions.frequency.1d");
    expect(frequencyKey("1mo")).toBeNull();
  });

  it("refuses what the API would refuse before sending it", () => {
    expect(formProblems(DIRECTION_DEFAULTS)).toEqual([]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, symbol: " " })).toEqual(["symbol"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, horizon: 0 })).toEqual(["horizon"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, horizon: 61 })).toEqual(["horizon"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, horizon: 2.5 })).toEqual(["horizon"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, alpha: 0 })).toEqual(["alpha"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, alpha: 0.6 })).toEqual(["alpha"]);
    expect(formProblems({ ...DIRECTION_DEFAULTS, alpha: Number.NaN })).toEqual(["alpha"]);
  });

  it("filters by a symbol only when one is written", () => {
    expect(symbolFilter("")).toBeUndefined();
    expect(symbolFilter("   ")).toBeUndefined();
    expect(symbolFilter(" BTC/USDT ")).toBe("BTC/USDT");
  });

  it("colours the drift as a status and flags only the outcomes that will never come", () => {
    expect(driftTone("insufficient")).toBe("neutral");
    expect(driftTone("ok")).toBe("good");
    expect(driftTone("watch")).toBe("warning");
    expect(driftTone("drift")).toBe("critical");
    expect(outcomeTone("pending")).toBe("accent");
    expect(outcomeTone("resolved")).toBe("neutral");
    expect(outcomeTone("gap")).toBe("warning");
    expect(outcomeTone("lost")).toBe("warning");
  });

  it("draws each stretch's hits and promise at its last call", () => {
    const record = {
      windows: [
        { first: "2026-01-01T00:00:00Z", last: "2026-01-05T00:00:00Z", hits: hits(0.4, 0.6) },
        { first: "2026-01-06T00:00:00Z", last: "2026-01-09T00:00:00Z", hits: hits(0.7, 0.58) },
      ],
    };
    expect(windowLines(record)).toEqual({
      hits: [
        { time: "2026-01-05T00:00:00Z", value: 0.4 },
        { time: "2026-01-09T00:00:00Z", value: 0.7 },
      ],
      promised: [
        { time: "2026-01-05T00:00:00Z", value: 0.6 },
        { time: "2026-01-09T00:00:00Z", value: 0.58 },
      ],
    });
    expect(windowLines({ windows: [] })).toEqual({ hits: [], promised: [] });
  });

  it("counts the calls still waiting and those already due", () => {
    const now = new Date("2026-01-10T00:00:00Z");
    const calls = [
      { due: "2026-01-09T00:00:00Z", outcome: { status: "pending" as const } },
      { due: "2026-01-11T00:00:00Z", outcome: { status: "pending" as const } },
      { due: "2026-01-01T00:00:00Z", outcome: { status: "resolved" as const } },
    ];
    expect(waiting(calls, now)).toEqual({ pending: 2, overdue: 1 });
  });

  it("calls skill only when the probabilities beat the base rate beyond chance", () => {
    expect(skillVerdict(null)).toBe("none");
    expect(skillVerdict({ skill: 0.08, mean_difference: 0.02, p_value: 0.01 })).toBe("skill");
    expect(skillVerdict({ skill: 0.08, mean_difference: 0.02, p_value: 0.2 })).toBe("unproven");
    expect(skillVerdict({ skill: 0.08, mean_difference: 0.02, p_value: null })).toBe("unproven"); // too few calls to test
    expect(skillVerdict({ skill: -0.05, mean_difference: -0.01, p_value: 0.9 })).toBe("worse");
    expect(skillVerdict({ skill: null, mean_difference: 0, p_value: null })).toBe("unproven");
  });

  it("says following the calls pays only beyond chance, and never when it returned nothing", () => {
    expect(followVerdict(undefined)).toBe("none");
    expect(followVerdict({ followed: 0.004, followed_p_value: 0.02 })).toBe("pays");
    expect(followVerdict({ followed: 0.004, followed_p_value: 0.3 })).toBe("unproven");
    expect(followVerdict({ followed: 0, followed_p_value: null })).toBe("loses");
    expect(followVerdict({ followed: -0.002, followed_p_value: 0.99 })).toBe("loses");
  });

  it("colours a verdict good beyond chance, critical when worse, neutral otherwise", () => {
    expect(scoringTone("skill")).toBe("good");
    expect(scoringTone("pays")).toBe("good");
    expect(scoringTone("worse")).toBe("critical");
    expect(scoringTone("loses")).toBe("critical");
    expect(scoringTone("unproven")).toBe("neutral");
    expect(scoringTone("none")).toBe("neutral");
  });
});
