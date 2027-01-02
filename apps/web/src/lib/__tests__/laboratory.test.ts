import { describe, expect, it } from "vitest";

import { bookView, familyOf, familySymbol, frontierRows, GRAZING, LABORATORY_DEFAULTS, laboratoryProblems, laboratoryRequest, luckCandidates, nearMisses, nightlyHour, nightOverdue, rewatchRequest, searchTrials, watchProblems, watchRequest, type SearchFamily, type Watch } from "@/lib/util/laboratory";

describe("searchTrials", () => {
  it("adds the earlier searches of the market to the search's own trials", () => {
    expect(searchTrials({ tried: 180, prior_tried: 2_000, deflated_by: 2_180 })).toEqual({
      tried: 180,
      prior: 2_000,
      deflatedBy: 2_180,
    });
  });

  it("reads a result kept before the registry as deflated by its own trials", () => {
    expect(searchTrials({ tried: 180 })).toEqual({ tried: 180, prior: 0, deflatedBy: 180 });
  });
});

describe("the family of a market", () => {
  const families: SearchFamily[] = [
    { symbol: "BTC/USDT", frequency: "4h", searches: 1, tried: 70, last: "2026-12-13T01:00:00Z" },
    { symbol: "BTC/USDT", frequency: "1d", searches: 2, tried: 200, last: "2026-12-12T01:00:00Z" },
  ];

  it("is the symbol trimmed and in capitals, at the screen's frequency", () => {
    expect(familySymbol("  btc/usdt ")).toBe("BTC/USDT");
    expect(familyOf(families, " btc/usdt")?.tried).toBe(200);
    expect(familyOf(families, "BTC/USDT", "4h")?.tried).toBe(70);
  });

  it("is none for a market never searched, or another name of it", () => {
    expect(familyOf(families, "BTC-USD")).toBeUndefined();
    expect(familyOf([], "BTC/USDT")).toBeUndefined();
  });
});

describe("the search form", () => {
  it("queues the market as the API counts it, with the seed drawn when left empty", () => {
    const form = { ...LABORATORY_DEFAULTS, symbol: " btc/usdt ", profile: "binance-spot", commission: "7.5" };

    expect(laboratoryRequest(form, () => 0.5)).toEqual({
      symbol: "BTC/USDT",
      preset: "fast",
      direction: "long",
      seed: 2 ** 30,
      profile: "binance-spot",
      commission_bps: 7.5,
      initial_capital: 10_000,
    });
    expect(laboratoryRequest({ ...form, seed: "42", profile: "", commission: "" }, () => 0.5)).toMatchObject({
      seed: 42,
      profile: null,
      commission_bps: null,
    });
  });

  it("says what cannot be sent", () => {
    expect(laboratoryProblems(LABORATORY_DEFAULTS)).toEqual([]);
    expect(laboratoryProblems({ ...LABORATORY_DEFAULTS, symbol: " ", initialCapital: 0, commission: "-1", seed: "1.5" })).toEqual([
      "symbol",
      "capital",
      "commission",
      "seed",
    ]);
    expect(laboratoryProblems({ ...LABORATORY_DEFAULTS, seed: "-3" })).toEqual(["seed"]);
  });
});

describe("watching a market every night", () => {
  const watch: Watch = {
    id: "8f6c2b1e-0000-4000-8000-000000000001",
    symbol: "BTC/USDT",
    frequency: "1d",
    preset: "balanced",
    direction: "short",
    profile: "binance-spot",
    taxable: null,
    commission_bps: 7.5,
    minimum_commission: null,
    slippage_bps: 2,
    initial_capital: 5_000,
    created_at: "2026-12-10T18:00:00Z",
    updated_at: "2026-12-12T18:00:00Z",
    next_night: "2026-12-14T01:00:00Z",
    last_night: "2026-12-13T01:00:04Z",
    last_job: "8f6c2b1e-0000-4000-8000-000000000002",
    nights: 3,
    skipped: 1,
  };

  it("asks for the search the form describes, without its seed: each night draws one", () => {
    const form = { ...LABORATORY_DEFAULTS, symbol: " btc/usdt ", seed: "42", commission: "" };

    expect(watchRequest(form)).toEqual({
      symbol: "BTC/USDT",
      preset: "fast",
      direction: "long",
      profile: null,
      commission_bps: null,
      initial_capital: 10_000,
    });
  });

  it("can watch with a seed the search would refuse, but not without a market", () => {
    expect(watchProblems({ ...LABORATORY_DEFAULTS, seed: "1.5" })).toEqual([]);
    expect(watchProblems({ ...LABORATORY_DEFAULTS, symbol: "", seed: "1.5" })).toEqual(["symbol"]);
  });

  it("warns only once a night is more than an hour past", () => {
    expect(nightOverdue(watch, new Date("2026-12-13T12:00:00Z"))).toBe(false);
    expect(nightOverdue(watch, new Date("2026-12-14T01:59:00Z"))).toBe(false);
    expect(nightOverdue(watch, new Date("2026-12-14T02:01:00Z"))).toBe(true);
  });

  it("re-arms a watch with the parameters it is watched with", () => {
    expect(rewatchRequest(watch)).toEqual({
      symbol: "BTC/USDT",
      frequency: "1d",
      preset: "balanced",
      direction: "short",
      profile: "binance-spot",
      taxable: null,
      commission_bps: 7.5,
      minimum_commission: null,
      slippage_bps: 2,
      initial_capital: 5_000,
    });
  });

  it("says the hour of the nights without its seconds", () => {
    expect(nightlyHour("01:00:00")).toBe("01:00");
    expect(nightlyHour("23:30:00")).toBe("23:30");
  });
});

describe("the luck of a search", () => {
  const candidate = (hash: string, deflated: { sharpe: number; threshold: number; trials: number } | null) =>
    ({ definition_hash: hash, deflated: deflated && { ...deflated, dsr: 0.5, sampled: 40 } }) as unknown as Parameters<typeof luckCandidates>[0][number];

  it("sets each candidate against the bar of the trials made when it was judged", () => {
    const found = luckCandidates([
      candidate("aaaaaaaaaaaa", { sharpe: 0.21, threshold: 0.12, trials: 180 }),
      candidate("bbbbbbbbbbbb", null), // no Sharpe ratio: nothing to set against the bar
      candidate("cccccccccccc", { sharpe: 0.1, threshold: 0.13, trials: 260 }),
    ]);

    expect(found).toEqual([
      { hash: "aaaaaaaaaaaa", trials: 180, sharpe: 0.21, bar: 0.12, clears: true },
      { hash: "cccccccccccc", trials: 260, sharpe: 0.1, bar: 0.13, clears: false },
    ]);
  });
});

describe("the near misses of a search", () => {
  type Gated = Parameters<typeof nearMisses>[0][number];
  const gated = (hash: string, near_miss: Gated["near_miss"]) => ({ definition_hash: hash, near_miss }) as unknown as Gated;

  it("lists the candidates one obstacle kept out, closest first and those without a scale last", () => {
    const found = nearMisses([
      gated("far000000000", { obstacle: "score", observed: 50, required: 76, gap: 26, gap_ratio: 26 / 76 }),
      gated("shaky0000000", { obstacle: "instability", observed: null, required: null, gap: null, gap_ratio: null }),
      gated("robust000000", null),
      gated("capped000000", { obstacle: "overfitting", observed: 0.55, required: 0.5, gap: 0.05, gap_ratio: 0.1 }),
      gated("close0000000", { obstacle: "score", observed: 75, required: 76, gap: 1, gap_ratio: 1 / 76 }),
    ]);

    expect(found.map((miss) => miss.hash)).toEqual(["close0000000", "capped000000", "far000000000", "shaky0000000"]);
    expect(found.map((miss) => miss.grazing)).toEqual([true, false, false, false]);
    expect(found[3]).toMatchObject({ obstacle: "instability", observed: null, required: null, ratio: null });
  });

  it("grazes the line only below 5 % of the threshold", () => {
    const at = (ratio: number) => nearMisses([gated("a", { obstacle: "score", observed: 0, required: 76, gap: 0, gap_ratio: ratio })])[0]?.grazing;

    expect(at(GRAZING - 0.001)).toBe(true);
    expect(at(GRAZING)).toBe(false);
  });
});

describe("the frontier of a search", () => {
  type Point = NonNullable<Parameters<typeof frontierRows>[0]["frontier"]>[number];
  const point = (hash: string, out_of_sample: number, gated = false) =>
    ({ definition_hash: hash, fitness: 1, out_of_sample, max_drawdown: -0.2, overfit_gap: 0.1, gated }) as unknown as Point;

  it("puts the best out-of-sample Sharpe first, ties by hash, and keeps whether the gate tested it", () => {
    const rows = frontierRows({ frontier: [point("b", 0.4), point("c", 1.2, true), point("a", 0.4)] });

    expect(rows.map((row) => row.hash)).toEqual(["c", "a", "b"]);
    expect(rows[0]).toEqual({ hash: "c", fitness: 1, sharpe: 1.2, drawdown: -0.2, gap: 0.1, gated: true });
  });

  it("reads a result kept before the frontier as having none", () => {
    expect(frontierRows({})).toEqual([]);
  });
});

describe("bookView", () => {
  type Book = NonNullable<Parameters<typeof bookView>[0]["book"]>;
  const significance = (sharpe: number | null, excludes_zero = false) => ({
    sharpe,
    low: sharpe == null ? null : sharpe - 1,
    high: sharpe == null ? null : sharpe + 1,
    confidence: 0.95,
    excludes_zero,
    psr: sharpe == null ? null : 0.8,
    min_track_record: sharpe == null ? null : 400,
    bars: 60,
  });
  const record = (total_return: number, sharpe: number | null = 1, max_drawdown = -0.1, excludes_zero = false) => ({ total_return, max_drawdown, significance: significance(sharpe, excludes_zero) });
  const hrp = { weights: [0.3, 0.7], holdout: record(0.044, 1.4, -0.05), effective_bets: 1.72, diversification: null };
  const book: Book = {
    members: [
      { definition_hash: "aaaaaaaaaaaaaaaa", fitness: 2, holdout: record(0.1) },
      { definition_hash: "bbbbbbbbbbbbbbbb", fitness: 1, holdout: record(0.02, null, 0) },
    ],
    variants: [{ definition_hash: "cccccccccccccccc", of: "aaaaaaaaaaaaaaaa", correlation: -0.91 }],
    threshold: 0.7,
    unmeasured: 1,
    correlation: [
      [1, null],
      [null, 1],
    ],
    equal: { weights: [0.5, 0.5], holdout: record(0.06), effective_bets: 2, diversification: 1.3 },
    hrp,
  };

  it("lists each member alone with its two weights, then the two portfolios", () => {
    const view = bookView({ book });

    expect(view?.lines.map((line) => [line.kind, line.hash, line.hrpWeight, line.equalWeight])).toEqual([
      ["member", "aaaaaaaaaaaaaaaa", 0.3, 0.5],
      ["member", "bbbbbbbbbbbbbbbb", 0.7, 0.5],
      ["equal", null, null, null],
      ["hrp", null, null, null],
    ]);
    expect(view?.lines[3]).toMatchObject({ totalReturn: 0.044, drawdown: -0.05, significance: { sharpe: 1.4, high: 2.4, bars: 60 } });
    expect(view?.lines[1]?.significance.sharpe).toBeNull(); // it never moved on the holdout
    expect(view?.variants).toEqual([{ hash: "cccccccccccccccc", of: "aaaaaaaaaaaaaaaa", correlation: -0.91 }]);
    expect(view?.correlation).toEqual({ labels: ["aaaaaaaaaaaa", "bbbbbbbbbbbb"], values: book.correlation });
    expect([view?.threshold, view?.unmeasured]).toEqual([0.7, 1]);
  });

  it("says how concentrated each portfolio is and how much it diversifies, and nothing of a member", () => {
    const view = bookView({ book });

    expect(view?.lines.map((line) => [line.effectiveBets, line.diversification])).toEqual([
      [null, null],
      [null, null],
      [2, 1.3],
      [1.72, null], // unmeasured, never a guess
    ]);
  });

  it("gives the sample every line is measured on and whether any is told from luck", () => {
    const view = bookView({ book });

    expect([view?.bars, view?.confidence]).toEqual([60, 0.95]);
    expect(view?.undistinguished).toBe(true); // every interval reaches zero
    const sure = { ...book, hrp: { ...hrp, holdout: record(0.044, 1.4, -0.05, true) } };
    expect(bookView({ book: sure })?.undistinguished).toBe(false);
  });

  it("has no portfolios and no correlations with a single source", () => {
    const view = bookView({ book: { ...book, members: book.members.slice(0, 1), correlation: [[1]], equal: null, hrp: null } });

    expect(view?.lines.map((line) => line.kind)).toEqual(["member"]);
    expect(view?.lines[0]).toMatchObject({ hrpWeight: null, equalWeight: null, effectiveBets: null });
    expect(view?.correlation).toBeNull();
  });

  it("weighs by equal parts alone when risk parity could not be computed", () => {
    const view = bookView({ book: { ...book, hrp: null } });

    expect(view?.lines.map((line) => line.kind)).toEqual(["member", "member", "equal"]);
    expect(view?.lines[0]).toMatchObject({ hrpWeight: null, equalWeight: 0.5 });
  });

  it("reads a result kept before the book as having none, and an empty book as measured on nothing", () => {
    expect(bookView({})).toBeNull();
    expect(bookView({ book: null })).toBeNull();
    const empty = bookView({ book: { ...book, members: [], variants: [], correlation: [], equal: null, hrp: null } });
    expect([empty?.lines, empty?.bars, empty?.undistinguished]).toEqual([[], null, false]);
  });
});
