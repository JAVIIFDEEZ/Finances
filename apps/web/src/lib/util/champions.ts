/**
 * Saved strategies of several markets held together (ADR-0089), as pure functions: where the
 * portfolio lives, how its members are named, which of its records a table shows and where on
 * its curve it was formed. None of this changes what the API measured.
 */

import type { Schemas } from "@/lib/api/client";

export type ChampionPortfolio = Schemas["ChampionPortfolioOut"];
export type PortfolioMember = Schemas["PortfolioMemberOut"];
export type PortfolioHeld = Schemas["PortfolioHeldOut"];
export type PortfolioRecord = Schemas["PortfolioRecordOut"];
type Point = PortfolioHeld["curve"][number];

/** The fewest strategies a portfolio holds: one alone diversifies nothing. */
export const MIN_MEMBERS = 2;
/** The most strategies a portfolio holds, as the API takes them. */
export const MAX_MEMBERS = 8;

const PICK = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}:[0-9a-f]{12}$/;

/** A saved strategy as the portfolio's address names it: `search_id:definition_hash`. */
export function pickOf(strategy: { search_id: string; definition_hash: string }): string {
  return `${strategy.search_id}:${strategy.definition_hash}`;
}

/**
 * The strategies an address picks, each once and in order, or `null` if it names one that
 * cannot exist or more than the API takes. No picks: the champions.
 */
export function picksOf(values: readonly string[]): string[] | null {
  if (values.some((pick) => !PICK.test(pick))) return null;
  const picks = [
    ...new Set(
      values.map((pick) => {
        const [search = "", hash = ""] = pick.split(":");
        return `${search.toLowerCase()}:${hash}`;
      }),
    ),
  ];
  return picks.length > MAX_MEMBERS ? null : picks;
}

/** Why a selection of saved strategies cannot be measured together, or `null` if it can. */
export type SelectionProblem = "few" | "many" | "repeated";

/**
 * Whether the strategies picked by hand make a portfolio the API measures: two to eight, and
 * each strategy of a market once (the same definition kept by two searches of one market is
 * one strategy, written as the core writes the market: trimmed, in capitals).
 */
export function selectionProblem(
  picked: readonly { symbol: string; frequency: string; definition_hash: string }[],
): SelectionProblem | null {
  if (picked.length < MIN_MEMBERS) return "few";
  if (picked.length > MAX_MEMBERS) return "many";
  const seen = picked.map(({ symbol, frequency, definition_hash }) => `${symbol.trim().toUpperCase()}|${frequency}|${definition_hash}`);
  return new Set(seen).size < seen.length ? "repeated" : null;
}

/** The page of a portfolio: the strategies picked, or the champions without any. */
export function portfolioHref(picks: readonly string[] = []): string {
  if (picks.length === 0) return "/laboratory/portfolio";
  const query = new URLSearchParams(picks.map((pick) => ["strategy", pick]));
  return `/laboratory/portfolio?${query.toString()}`;
}

/** A short name per member, its market and frequency, with its hash only where they repeat. */
export function memberLabels(members: readonly Pick<PortfolioMember, "strategy">[]): string[] {
  const markets = members.map(({ strategy }) => `${strategy.symbol} · ${strategy.frequency}`);
  return markets.map((market, index) =>
    markets.indexOf(market) === markets.lastIndexOf(market)
      ? market
      : `${market} · ${members[index]?.strategy.definition_hash.slice(0, 6) ?? ""}`,
  );
}

/** The way of holding them that the evidence judges, and the other one if there is. */
export function heldWays(data: Pick<ChampionPortfolio, "held" | "hrp" | "equal">): { way: "hrp" | "equal"; held: PortfolioHeld }[] {
  const ways: { way: "hrp" | "equal"; held: PortfolioHeld }[] = [];
  if (data.hrp) ways.push({ way: "hrp", held: data.hrp });
  ways.push({ way: "equal", held: data.equal });
  return data.held === "equal" ? ways.reverse() : ways;
}

export interface RecordRow {
  window: "inSample" | "forward";
  record: PortfolioRecord | null;
}

/** Its record before it could be formed, which is flattered, and after, which no one saw. */
export function recordRows(held: Pick<PortfolioHeld, "in_sample" | "forward">): RecordRow[] {
  return [
    { window: "inSample", record: held.in_sample },
    { window: "forward", record: held.forward ?? null },
  ];
}

/** The point of a curve on the session the portfolio was formed, if the curve has a value there. */
export function formedPoint(curve: readonly Point[], formed: string): { time: string; value: number } | null {
  const point = curve.find((candidate) => candidate.time === formed);
  return point?.value == null ? null : { time: point.time, value: point.value };
}

/** The pairs that are one source of return, by name, strongest first. */
export function sameSourceRows(data: Pick<ChampionPortfolio, "same_source" | "members">): { first: string; second: string; correlation: number }[] {
  const labels = memberLabels(data.members);
  return [...data.same_source]
    .sort((a, b) => Math.abs(b.correlation) - Math.abs(a.correlation))
    .map((pair) => ({ first: labels[pair.first] ?? "", second: labels[pair.second] ?? "", correlation: pair.correlation }));
}

/** The distinct currencies of the members: each return stays in its own. */
export function currencies(members: readonly Pick<PortfolioMember, "currency">[]): string[] {
  return [...new Set(members.map((member) => member.currency))];
}
