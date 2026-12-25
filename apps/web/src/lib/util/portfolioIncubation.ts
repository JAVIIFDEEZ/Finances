/**
 * A portfolio's incubation (ADR-0090), as pure functions: what to fix from the portfolio held,
 * how its members are named and what its verdict draws. The gate is the one of a strategy
 * (`incubation.ts`); none of this changes what the API judged.
 */

import type { Schemas } from "@/lib/api/client";
import type { ChampionPortfolio } from "@/lib/util/champions";

export type PortfolioIncubation = Schemas["PortfolioIncubationOut"];
export type PortfolioIncubationRequest = Schemas["PortfolioIncubationIn"];
export type PortfolioIncubationVerdict = Schemas["PortfolioIncubationVerdictOut"];
export type IncubatedMember = Schemas["IncubatedMemberOut"];
export type IncubatedMemberRecord = Schemas["IncubatedMemberRecordOut"];
type Frequency = Schemas["Frequency"];

/** Methodology note of how a portfolio is incubated. */
export const PORTFOLIO_INCUBATION_NOTE = "portfolio_incubation";

/**
 * The portfolio to fix: each strategy in its market and frequency, with its weight in the way
 * of holding them that the evidence judges, at its market's own costs and under the floor.
 */
export function fromChampionPortfolio(data: Pick<ChampionPortfolio, "members" | "held" | "hrp" | "equal">): PortfolioIncubationRequest {
  const held = data.held === "hrp" && data.hrp ? data.hrp : data.equal;
  return {
    members: data.members.map(({ strategy }, index) => ({
      symbol: strategy.symbol,
      frequency: strategy.frequency as Frequency,
      strategy: strategy.strategy,
      weight: held.weights[index] ?? 0,
    })),
  };
}

/** What a member trades on its market: its frequency and its strategy's name, or its hash. */
export function incubatedStrategy(member: Pick<IncubatedMember, "frequency" | "name" | "definition_hash">, name: (classic: string) => string): string {
  return `${member.frequency} · ${member.name ? name(member.name) : member.definition_hash.slice(0, 6)}`;
}

/** A short name per member: its market, frequency and strategy. */
export function incubatedLabel(member: Pick<IncubatedMember, "symbol" | "frequency" | "name" | "definition_hash">, name: (classic: string) => string): string {
  return `${member.symbol} · ${incubatedStrategy(member, name)}`;
}

/** Whether no session shared by every market has closed since it was fixed. */
export function portfolioNotStarted(verdict: Pick<PortfolioIncubationVerdict, "sessions">): boolean {
  return verdict.sessions === 0;
}

/** The value of each unit of capital, session by session, as the chart draws it. */
export function valuePoints(verdict: Pick<PortfolioIncubationVerdict, "value">): { time: string; value: number }[] {
  return verdict.value.map(({ session, value }) => ({ time: session, value }));
}

/**
 * Each member's record next to its weight as fixed; the member whose decay came first is
 * marked, since it is what a reader looks for when the portfolio decays.
 */
export function memberRows(verdict: Pick<PortfolioIncubationVerdict, "portfolio" | "members">): { member: IncubatedMember; record: IncubatedMemberRecord; firstDecay: boolean }[] {
  const decays = verdict.members.map((record) => record.decayed_at).filter((date): date is string => date != null);
  const first = decays.length > 0 ? decays.reduce((a, b) => (a <= b ? a : b)) : null;
  return verdict.portfolio.members.flatMap((member, index) => {
    const record = verdict.members[index];
    return record ? [{ member, record, firstDecay: first !== null && record.decayed_at === first }] : [];
  });
}
