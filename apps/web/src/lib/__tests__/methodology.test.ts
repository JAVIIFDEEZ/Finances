import { describe, expect, it } from "vitest";

import { CONTROL_NOTES, adrLabel, byArea, decisionHref, fold, matches, noteHref, type MethodNote } from "@/lib/util/methodology";
import { COMPONENTS } from "@/lib/util/robustness";

function note(key: string, area: MethodNote["area"], overrides: Partial<MethodNote> = {}): MethodNote {
  return {
    key,
    area,
    area_title: area === "risk" ? "Riesgo" : "Robustez",
    title: key,
    definition: "Qué es.",
    method: "Cómo se calcula.",
    limits: "Qué no dice.",
    references: [],
    decisions: [],
    figures: [],
    ...overrides,
  };
}

describe("byArea", () => {
  it("groups the notes by area in the order they come", () => {
    const groups = byArea([note("sharpe", "risk"), note("sortino", "risk"), note("pbo", "robustness")]);

    expect(groups.map((group) => [group.area, group.title, group.notes.map((n) => n.key)])).toEqual([
      ["risk", "Riesgo", ["sharpe", "sortino"]],
      ["robustness", "Robustez", ["pbo"]],
    ]);
  });

  it("gives nothing for no notes", () => {
    expect(byArea([])).toEqual([]);
  });
});

describe("matches", () => {
  const sharpe = note("sharpe", "risk", {
    title: "Ratio de Sharpe",
    definition: "Rentabilidad por unidad de riesgo.",
    figures: ["MetricsOut.sharpe_ratio"],
  });

  it("finds every word without minding accents or case", () => {
    expect(fold("Rentabilidad ÁÉÍ")).toBe("rentabilidad aei");
    expect(matches(sharpe, "")).toBe(true);
    expect(matches(sharpe, "  ")).toBe(true);
    expect(matches(sharpe, "SHARPE riesgo")).toBe(true);
    expect(matches(sharpe, "rentabilidád")).toBe(true);
    expect(matches(sharpe, "sharpe_ratio")).toBe(true); // a field of the API
    expect(matches(sharpe, "sharpe volatilidad")).toBe(false);
  });
});

describe("links", () => {
  it("point at a note by its key and cite an ADR with four digits", () => {
    expect(noteHref("deflated_sharpe")).toBe("/methodology#deflated_sharpe");
    expect(adrLabel(54)).toBe("ADR-0054");
    expect(adrLabel(7)).toBe("ADR-0007");
  });

  it("open each decision's own document, not the index", () => {
    expect(decisionHref({ number: 54, document: "docs/adr/0054-robustness-verdict-and-bias-checks.md" })).toBe(
      "https://github.com/JAVIIFDEEZ/Finances/blob/development/docs/adr/0054-robustness-verdict-and-bias-checks.md",
    );
  });

  it("explain every control of the robustness verdict", () => {
    for (const component of COMPONENTS) expect(CONTROL_NOTES[component]).toBeTruthy();
    expect(CONTROL_NOTES.lookahead).toBe("lookahead");
    expect(CONTROL_NOTES.drift).toBe("recursive_drift");
  });
});
