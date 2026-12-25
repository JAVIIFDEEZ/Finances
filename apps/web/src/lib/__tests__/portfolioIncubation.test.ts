import { describe, expect, it } from "vitest";

import type { ChampionPortfolio, PortfolioHeld, PortfolioMember } from "@/lib/util/champions";
import {
  fromChampionPortfolio,
  incubatedLabel,
  incubatedStrategy,
  memberRows,
  portfolioNotStarted,
  valuePoints,
  type IncubatedMember,
  type IncubatedMemberRecord,
  type PortfolioIncubationVerdict,
} from "@/lib/util/portfolioIncubation";

const SMA = { entry: [], exit: [] } as unknown as PortfolioMember["strategy"]["strategy"];

function saved(symbol: string, frequency: string, hash: string): Pick<PortfolioMember, "strategy"> {
  return { strategy: { symbol, frequency, definition_hash: hash, strategy: SMA } as PortfolioMember["strategy"] };
}

function held(weights: number[]): PortfolioHeld {
  return { weights } as PortfolioHeld;
}

function member(symbol: string, weight: number, name: string | null = null): IncubatedMember {
  return { symbol, frequency: "1d", definition_hash: "abcdefabcdef", name, weight } as IncubatedMember;
}

function record(symbol: string, decayed_at: string | null = null): IncubatedMemberRecord {
  return { symbol, decayed_at } as IncubatedMemberRecord;
}

describe("fixing the portfolio held", () => {
  const members = [saved("BARS.MC", "1d", "aaaaaaaaaaaa"), saved("AAPL", "1h", "bbbbbbbbbbbb")] as ChampionPortfolio["members"];

  it("takes each strategy with its weight in the way the evidence judges", () => {
    const request = fromChampionPortfolio({ members, held: "hrp", hrp: held([0.7, 0.3]), equal: held([0.5, 0.5]) });

    expect(request).toEqual({
      members: [
        { symbol: "BARS.MC", frequency: "1d", strategy: SMA, weight: 0.7 },
        { symbol: "AAPL", frequency: "1h", strategy: SMA, weight: 0.3 },
      ],
    });
    expect(request.initial_capital).toBeUndefined(); // the API's capital, and its floor
    expect(request.policy).toBeUndefined();
  });

  it("holds them equally when that is what is judged, or when there is no HRP", () => {
    const weights = (data: Parameters<typeof fromChampionPortfolio>[0]) => fromChampionPortfolio(data).members.map((m) => m.weight);

    expect(weights({ members, held: "equal", hrp: held([0.7, 0.3]), equal: held([0.5, 0.5]) })).toEqual([0.5, 0.5]);
    expect(weights({ members, held: "hrp", hrp: null, equal: held([0.5, 0.5]) })).toEqual([0.5, 0.5]);
  });
});

describe("a portfolio in incubation", () => {
  it("names each member by market, frequency and strategy, or its hash", () => {
    const name = (classic: string) => `<${classic}>`;

    expect(incubatedLabel(member("BARS.MC", 0.5, "sma_crossover"), name)).toBe("BARS.MC · 1d · <sma_crossover>");
    expect(incubatedLabel(member("BARS.MC", 0.5), name)).toBe("BARS.MC · 1d · abcdef");
    expect(incubatedStrategy(member("BARS.MC", 0.5, "sma_crossover"), name)).toBe("1d · <sma_crossover>");
  });

  it("has not started until a session shared by every market has closed", () => {
    expect(portfolioNotStarted({ sessions: 0 })).toBe(true);
    expect(portfolioNotStarted({ sessions: 1 })).toBe(false);
  });

  it("draws its value session by session", () => {
    const value = [
      { session: "2026-12-21", value: 1.01 },
      { session: "2026-12-22", value: 0.99 },
    ];

    expect(valuePoints({ value })).toEqual([
      { time: "2026-12-21", value: 1.01 },
      { time: "2026-12-22", value: 0.99 },
    ]);
  });

  it("puts each member next to its record and marks the decay that came first", () => {
    const portfolio = { members: [member("A", 0.4), member("B", 0.3), member("C", 0.3)] } as PortfolioIncubationVerdict["portfolio"];
    const verdict = { portfolio, members: [record("A", "2026-12-20T00:00:00Z"), record("B", "2026-12-18T00:00:00Z"), record("C")] };

    const rows = memberRows(verdict);

    expect(rows.map((row) => [row.member.symbol, row.record.symbol, row.firstDecay])).toEqual([
      ["A", "A", false],
      ["B", "B", true],
      ["C", "C", false],
    ]);
    expect(memberRows({ portfolio, members: [record("A"), record("B"), record("C")] }).some((row) => row.firstDecay)).toBe(false);
  });
});
