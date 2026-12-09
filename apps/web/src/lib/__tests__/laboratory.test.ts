import { describe, expect, it } from "vitest";

import {
  DIRECTIONS,
  STANDINGS,
  generationLabel,
  laboratoryRequest,
  mainWeakness,
  roundSummaries,
  searchSeries,
  shortHash,
  standingTone,
  tally,
  type Candidate,
  type Generation,
} from "@/lib/util/laboratory";

const FORM = {
  symbol: " san.mc ",
  start: "",
  end: "2025-06-30",
  profile: "",
  commission: "",
  initialCapital: 10_000,
  preset: "fast" as const,
  direction: "" as const,
  seed: "",
};

function generation(round: number, index: number, best: number | null, evaluations: number): Generation {
  return { round, index, best, mean: best === null ? null : best / 2, diversity: 10, evaluations, mutation_rate: 0.35, hypermutation: false };
}

function candidate(standing: Candidate["standing"]): Candidate {
  return { standing } as Candidate;
}

describe("laboratory", () => {
  it("leaves out what the form leaves empty, so the preset's side and seed apply", () => {
    expect(laboratoryRequest(FORM)).toEqual({
      symbol: "SAN.MC",
      start: null,
      end: "2025-06-30",
      profile: null,
      commission_bps: null,
      initial_capital: 10_000,
      preset: "fast",
      direction: null,
      seed: null,
    });
  });

  it("sends the side, a whole seed and the commission when they are given", () => {
    const request = laboratoryRequest({ ...FORM, direction: "auto", seed: "7", commission: "2.5", profile: "XMAD" });

    expect([request.direction, request.seed, request.commission_bps, request.profile]).toEqual(["auto", 7, 2.5, "XMAD"]);
  });

  it("does not send a seed the API would refuse", () => {
    expect([laboratoryRequest({ ...FORM, seed: "-1" }).seed, laboratoryRequest({ ...FORM, seed: "1.5" }).seed, laboratoryRequest({ ...FORM, seed: "x" }).seed]).toEqual([null, null, null]);
  });

  it("offers every side the API searches", () => {
    expect(DIRECTIONS).toEqual(["long", "short", "both", "auto"]);
  });

  it("wears the colour of what a standing claims", () => {
    expect(STANDINGS.map(standingTone)).toEqual(["good", "warning", "neutral"]);
  });

  it("says why a candidate is not robust: its main weakness", () => {
    const judged = (verdict: "robust" | "fragile" | "overfit", weaknesses: Candidate["verdict"]["weaknesses"]) =>
      ({ verdict: { verdict, weaknesses } }) as Pick<Candidate, "verdict">;

    expect(mainWeakness(judged("overfit", ["high_pbo", "not_significant"]))).toBe("high_pbo");
    expect(mainWeakness(judged("fragile", []))).toBeNull();
    expect(mainWeakness(judged("robust", ["low_dsr"]))).toBeNull(); // robust all the same
  });

  it("counts the robust candidates as those the holdout tested, validated or not", () => {
    const result = { candidates: [candidate("rejected"), candidate("candidate"), candidate("validated"), candidate("rejected")] };

    expect(tally(result)).toEqual({ tested: 4, robust: 2, validated: 1 });
  });

  it("numbers the generations, with their round when there are several", () => {
    expect([generationLabel({ round: 0, index: 4 }, 1), generationLabel({ round: 1, index: 0 }, 2)]).toEqual(["5", "2·1"]);
  });

  it("charts the best and the mean of each generation, a gap where none had a fitness", () => {
    const result = { rounds: 2, generations: [generation(0, 0, null, 24), generation(0, 1, 0.8, 40), generation(1, 0, 0.5, 24)] };

    expect(searchSeries(result)).toEqual({ labels: ["1·1", "1·2", "2·1"], best: [null, 0.8, 0.5], mean: [null, 0.4, 0.25] });
  });

  it("sums up each round as its last generation left it", () => {
    const result = { generations: [generation(0, 0, 0.2, 24), generation(0, 1, 0.8, 40), generation(1, 0, 0.5, 24)] };

    expect(roundSummaries(result)).toEqual([
      { round: 1, generations: 2, best: 0.8, evaluations: 40 },
      { round: 2, generations: 1, best: 0.5, evaluations: 24 },
    ]);
  });

  it("shortens a hash to what tells candidates apart", () => {
    expect(shortHash("0123456789abcdef")).toBe("0123456789");
  });
});
