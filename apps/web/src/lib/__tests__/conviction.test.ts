import { describe, expect, it } from "vitest";

import { convictionTone, convictionVerdict, outcomes, sizeBins, sizeSummary, unlabelled, type BarrierLabels, type Conviction } from "@/lib/util/conviction";

const LABELS: BarrierLabels = {
  labelled: 10,
  targets: 4,
  stops: 5,
  timeouts: 1,
  warming: 2,
  flat: 0,
  unresolved: 1,
  right: 0.4,
  held: 3.5,
  profit_mult: 2,
  stop_mult: 1,
  horizon: 10,
  vol_window: 20,
};

function overlay(applied: boolean, improves: boolean | null): Conviction {
  return {
    definition_hash: "abc",
    applied,
    refusal: applied ? null : "no_edge",
    signals: 13,
    hurdle: 0.003,
    floor: 0.5,
    labels: LABELS,
    model: null,
    sizes: [],
    taken: 0,
    flat: null,
    sized: null,
    sharpe_flat: null,
    sharpe_sized: null,
    improves,
  };
}

describe("convictionVerdict", () => {
  it("reads a refusal before anything it did not measure", () => {
    expect(convictionVerdict(overlay(false, null))).toBe("refused");
    expect(convictionVerdict(overlay(true, null))).toBe("unmeasured");
  });

  it("says whether the conviction raised the Sharpe ratio out of sample", () => {
    expect(convictionVerdict(overlay(true, true))).toBe("improves");
    expect(convictionVerdict(overlay(true, false))).toBe("worsens");
    expect(convictionTone("improves")).toBe("good");
    expect(convictionTone("worsens")).toBe("warning");
    expect(convictionTone("refused")).toBe("neutral");
  });
});

describe("the barriers", () => {
  it("share the labelled signals among the barrier each touched first", () => {
    expect(outcomes(LABELS)).toEqual([
      { key: "targets", count: 4, share: 0.4 },
      { key: "stops", count: 5, share: 0.5 },
      { key: "timeouts", count: 1, share: 0.1 },
    ]);
    expect(unlabelled(LABELS)).toBe(3);
  });

  it("have no share without a labelled signal", () => {
    const none = { ...LABELS, labelled: 0, targets: 0, stops: 0, timeouts: 0 };
    expect(outcomes(none).map((outcome) => outcome.share)).toEqual([null, null, null]);
  });
});

describe("sizeBins", () => {
  it("draws the sizes it took and leaves the skipped ones out", () => {
    const bins = sizeBins([0, 0, 0.05, 0.12, 0.5, 1]);
    expect(bins).toHaveLength(10);
    expect(bins.reduce((total, bin) => total + bin.count, 0)).toBe(4);
    expect(bins[0]?.count).toBe(1);
    expect(bins[9]).toMatchObject({ upper: 1, count: 1 });
  });

  it("has nothing to draw when every signal was skipped", () => {
    expect(sizeBins([0, 0])).toEqual([]);
  });
});

describe("sizeSummary", () => {
  it("counts the signals taken and skipped and sizes those taken", () => {
    expect(sizeSummary([0, 0.2, 0.4, 0, 0.9])).toEqual({ taken: 3, skipped: 2, mean: 0.5, median: 0.4 });
    expect(sizeSummary([0.2, 0.4])).toMatchObject({ median: expect.closeTo(0.3, 10) as number });
  });

  it("has no size when every signal was skipped", () => {
    expect(sizeSummary([0, 0])).toEqual({ taken: 0, skipped: 2, mean: null, median: null });
  });
});
