/**
 * The methodology (ADR-0057): how each figure is computed, as the API serves it, and what the
 * screen decides from it as pure functions. The notes are grouped by area, searched without
 * minding accents or case, and linked from the figures they explain.
 */

import type { Schemas } from "@/lib/api/client";
import type { ComponentCode } from "@/lib/util/robustness";

export type MethodNote = Schemas["MethodNoteOut"];
export type Area = MethodNote["area"];

/** The notes of one area, with its name. */
export interface AreaNotes {
  area: Area;
  title: string;
  notes: MethodNote[];
}

export type Decision = MethodNote["decisions"][number];

/** Where the repository's documents are read, on the branch that is developed. */
export const REPOSITORY_DOCUMENTS = "https://github.com/JAVIIFDEEZ/Finances/blob/development/";

/** The notes grouped by area, in the order the API gives them. */
export function byArea(notes: readonly MethodNote[]): AreaNotes[] {
  const groups: AreaNotes[] = [];
  for (const note of notes) {
    const last = groups.at(-1);
    if (last?.area === note.area) last.notes.push(note);
    else groups.push({ area: note.area, title: note.area_title, notes: [note] });
  }
  return groups;
}

/** A text folded for searching: lower case, without accents. */
export function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

/** Whether a note holds every word of `query` (in its title, its texts or its fields). */
export function matches(note: MethodNote, query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const text = fold([note.title, note.area_title, note.definition, note.method, note.limits, ...note.figures].join(" "));
  return words.every((word) => text.includes(word));
}

/** The address of a note on the methodology screen. */
export function noteHref(key: string): string {
  return `/methodology#${encodeURIComponent(key)}`;
}

/** The address of a decision's document (`docs/adr/0054-….md`, as the API gives it). */
export function decisionHref(decision: Decision): string {
  return `${REPOSITORY_DOCUMENTS}${decision.document.split("/").map(encodeURIComponent).join("/")}`;
}

/** An ADR as it is cited: `ADR-0054`. */
export function adrLabel(adr: number): string {
  return `ADR-${String(adr).padStart(4, "0")}`;
}

/** The note that explains each control of the robustness verdict. */
export const CONTROL_NOTES: Readonly<Record<ComponentCode | "lookahead" | "drift", string>> = {
  pbo: "pbo",
  dsr: "deflated_sharpe",
  walk_forward: "walk_forward",
  bootstrap: "trade_bootstrap",
  permutation: "permutation",
  lookahead: "lookahead",
  drift: "recursive_drift",
};
