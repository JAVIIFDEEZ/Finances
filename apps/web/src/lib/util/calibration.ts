/**
 * The calibration of the robustness verdict (ADR-0058), as the API serves it, and what the
 * methodology screen decides from it as pure functions: which approvals go in each table, the
 * bands of true Sharpe ratio a chart is drawn over, and whether a rate meets the limit.
 */

import type { Schemas } from "@/lib/api/client";

export type Calibration = Schemas["VerdictCalibrationOut"];
export type Approval = Schemas["ApprovalOut"];
export type Policy = Schemas["PolicyOut"];
export type PolicyName = Policy["name"];
export type Preset = Approval["preset"];
export type Procedure = Approval["procedure"];

/** The budgets, from the cheapest. */
export const PRESETS: readonly Preset[] = ["fast", "balanced", "thorough"];

/** A band of true Sharpe ratio: the strategies that lose, or a range of edge. */
export interface Band {
  key: string;
  truth: "losing" | "edge";
  from: number | null;
  to: number | null;
}

/** The lengths of the calibration's worlds, in bars, the shortest first. */
export function lengths(calibration: Calibration): number[] {
  return [...new Set(calibration.approvals.map((a) => a.bars))].sort((a, b) => a - b);
}

/** The key of an approval's band (`losing`, `1-1.5`, `3-`). */
export function bandKey(approval: Pick<Approval, "truth" | "edge_from" | "edge_to">): string {
  if (approval.truth === "losing") return "losing";
  return `${approval.edge_from ?? ""}-${approval.edge_to ?? ""}`;
}

/** Every band of true Sharpe ratio in the calibration: the strategies that lose first. */
export function bands(calibration: Calibration): Band[] {
  const found = new Map<string, Band>();
  for (const a of calibration.approvals) {
    if (a.truth === "null") continue;
    found.set(bandKey(a), { key: bandKey(a), truth: a.truth, from: a.edge_from, to: a.edge_to });
  }
  return [...found.values()].sort((a, b) => (a.truth === "losing" ? -1 : b.truth === "losing" ? 1 : (a.from ?? 0) - (b.from ?? 0)));
}

/** What one policy approves in null worlds of one length, budget by budget. */
export function falsePositives(calibration: Calibration, policy: PolicyName, bars: number, procedure: Procedure): Approval[] {
  return calibration.approvals
    .filter((a) => a.policy === policy && a.bars === bars && a.procedure === procedure && a.truth === "null")
    .sort((a, b) => PRESETS.indexOf(a.preset) - PRESETS.indexOf(b.preset));
}

/** The approval of one kind, if it was measured. */
export function approvalOf(
  calibration: Calibration,
  where: { policy: PolicyName; bars: number; preset: Preset; procedure: Procedure; band: string | null },
): Approval | undefined {
  return calibration.approvals.find(
    (a) =>
      a.policy === where.policy &&
      a.bars === where.bars &&
      a.preset === where.preset &&
      a.procedure === where.procedure &&
      (where.band === null ? a.truth === "null" : a.truth !== "null" && bandKey(a) === where.band),
  );
}

/** One policy's rate in each band, `null` where it was not measured. */
export function powerRates(
  calibration: Calibration,
  where: { policy: PolicyName; bars: number; preset: Preset; procedure: Procedure },
): (number | null)[] {
  return bands(calibration).map((band) => approvalOf(calibration, { ...where, band: band.key })?.rate ?? null);
}

/**
 * How often one policy says robust where the true Sharpe ratio is at least `from`, every band
 * pooled; `null` if nothing was tested there.
 */
export function powerFrom(
  calibration: Calibration,
  where: { policy: PolicyName; bars: number; preset: Preset; procedure: Procedure },
  from: number,
): { tested: number; approved: number; rate: number } | null {
  const found = calibration.approvals.filter(
    (a) =>
      a.policy === where.policy &&
      a.bars === where.bars &&
      a.preset === where.preset &&
      a.procedure === where.procedure &&
      a.truth === "edge" &&
      (a.edge_from ?? Number.NEGATIVE_INFINITY) >= from,
  );
  const tested = found.reduce((total, a) => total + a.tested, 0);
  const approved = found.reduce((total, a) => total + a.approved, 0);
  return tested === 0 ? null : { tested, approved, rate: approved / tested };
}

/** Whether a rate stays at or below the limit beyond doubt (the top of its interval does). */
export function withinLimit(approval: Approval, limit: number): boolean | null {
  return approval.high === null ? null : approval.high <= limit;
}

/** A policy by name. */
export function policyOf(calibration: Calibration, name: PolicyName): Policy | undefined {
  return calibration.policies.find((p) => p.name === name);
}
