import { describe, expect, it } from "vitest";

import {
  currencies,
  formedPoint,
  heldWays,
  memberLabels,
  pickOf,
  picksOf,
  portfolioHref,
  recordRows,
  sameSourceRows,
  selectionProblem,
  type ChampionPortfolio,
  type PortfolioHeld,
  type PortfolioMember,
} from "@/lib/util/champions";

const SEARCH = "0b7d3c3e-2f7a-4f0e-9f6c-6a1d2a3b4c5d";
const OTHER = "1c8e4d4f-3a8b-4a1f-8a7d-7b2e3b4c5d6e";
const HASH = "abcabcabcabc";
const PICK = `${SEARCH}:${HASH}`;

function member(symbol: string, frequency: string, hash: string, currency = "EUR"): Pick<PortfolioMember, "strategy" | "currency"> {
  return { strategy: { symbol, frequency, definition_hash: hash } as PortfolioMember["strategy"], currency };
}

function held(total: number): PortfolioHeld {
  const record = { total_return: total, max_drawdown: -0.1, significance: {} as PortfolioHeld["in_sample"]["significance"] };
  return { weights: [0.5, 0.5], in_sample: record, forward: null, effective_bets: 2, diversification: 1.2, curve: [] };
}

describe("the portfolio's address", () => {
  it("names the strategies picked, and reads them back", () => {
    const href = portfolioHref([PICK, `${OTHER}:${HASH}`]);

    expect(href).toBe(`/laboratory/portfolio?strategy=${encodeURIComponent(PICK)}&strategy=${encodeURIComponent(`${OTHER}:${HASH}`)}`);
    const query = new URLSearchParams(href.split("?")[1]);
    expect(picksOf(query.getAll("strategy"))).toEqual([PICK, `${OTHER}:${HASH}`]);
  });

  it("is the champions' without picks", () => {
    expect(portfolioHref()).toBe("/laboratory/portfolio");
    expect(picksOf([])).toEqual([]);
  });

  it("names a saved strategy by its search and hash", () => {
    expect(pickOf({ search_id: SEARCH, definition_hash: HASH })).toBe(PICK);
  });

  it("keeps each pick once, with the search in lower case", () => {
    expect(picksOf([PICK, PICK.toUpperCase().replace(HASH.toUpperCase(), HASH), PICK])).toEqual([PICK]);
  });

  it("names nothing that cannot exist, nor more than eight", () => {
    expect(picksOf(["not-a-pick"])).toBeNull();
    expect(picksOf([`${SEARCH}:NOT-A-HASH`])).toBeNull();
    const nine = Array.from({ length: 9 }, (_, i) => `${SEARCH}:${String(i).repeat(12)}`);
    expect(picksOf(nine)).toBeNull();
    expect(picksOf(nine.slice(0, 8))).toHaveLength(8);
  });
});

describe("the members' names", () => {
  it("are their market and frequency, with the hash only where they repeat", () => {
    const labels = memberLabels([member("BTC/USDT", "1d", "aaaaaa111111"), member("SAN.MC", "1d", HASH), member("BTC/USDT", "1d", "bbbbbb222222")]);

    expect(labels).toEqual(["BTC/USDT · 1d · aaaaaa", "SAN.MC · 1d", "BTC/USDT · 1d · bbbbbb"]);
  });

  it("list each currency once", () => {
    expect(currencies([member("A", "1d", HASH), member("B", "1d", HASH, "USD"), member("C", "1d", HASH)])).toEqual(["EUR", "USD"]);
  });
});

describe("the ways of holding them", () => {
  it("put first the one the evidence judges", () => {
    const hrp = held(0.2);
    const equal = held(0.1);

    expect(heldWays({ held: "hrp", hrp, equal }).map((w) => w.way)).toEqual(["hrp", "equal"]);
    expect(heldWays({ held: "equal", hrp: null, equal }).map((w) => w.way)).toEqual(["equal"]);
  });

  it("show the record before it was formed and after, even if there is none yet", () => {
    const rows = recordRows(held(0.2));

    expect(rows.map((row) => row.window)).toEqual(["inSample", "forward"]);
    expect(rows[1]?.record).toBeNull();
  });
});

describe("the curve", () => {
  it("marks the session it was formed on, if it has it", () => {
    const curve = [
      { time: "2024-01-02", value: 1 },
      { time: "2024-01-03", value: 1.1 },
    ];

    expect(formedPoint(curve, "2024-01-03")).toEqual({ time: "2024-01-03", value: 1.1 });
    expect(formedPoint(curve, "2024-01-04")).toBeNull();
    expect(formedPoint([{ time: "2024-01-03", value: null }], "2024-01-03")).toBeNull();
  });
});

describe("the same source", () => {
  it("names the pairs, strongest first, whatever their sign", () => {
    const data = {
      members: [member("A.MC", "1d", HASH), member("B.MC", "1d", HASH), member("C.MC", "1d", HASH)] as ChampionPortfolio["members"],
      same_source: [
        { first: 0, second: 1, correlation: 0.75 },
        { first: 1, second: 2, correlation: -0.9 },
      ],
    };

    expect(sameSourceRows(data)).toEqual([
      { first: "B.MC · 1d", second: "C.MC · 1d", correlation: -0.9 },
      { first: "A.MC · 1d", second: "B.MC · 1d", correlation: 0.75 },
    ]);
  });
});

describe("selectionProblem", () => {
  const pick = (symbol: string, hash: string, frequency = "1d") => ({ symbol, frequency, definition_hash: hash });

  it("measures two to eight strategies", () => {
    expect(selectionProblem([pick("SAN.MC", HASH)])).toBe("few");
    expect(selectionProblem([pick("SAN.MC", HASH), pick("^GSPC", HASH)])).toBeNull();
    const many = Array.from({ length: 9 }, (_, index) => pick(`S${index}.MC`, HASH));
    expect(selectionProblem(many.slice(0, 8))).toBeNull();
    expect(selectionProblem(many)).toBe("many");
  });

  it("holds each strategy of a market once, as the core writes the market", () => {
    expect(selectionProblem([pick("btc/usdt", HASH), pick(" BTC/USDT", HASH)])).toBe("repeated");
    expect(selectionProblem([pick("SAN.MC", HASH), pick("SAN.MC", "defdefdefdef")])).toBeNull();
    expect(selectionProblem([pick("SAN.MC", HASH), pick("SAN.MC", HASH, "1h")])).toBeNull();
  });
});
