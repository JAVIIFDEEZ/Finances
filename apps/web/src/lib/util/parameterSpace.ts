import type { components } from "@/lib/api/schema";

type Schemas = components["schemas"];

export type ParameterSpace = Schemas["ParameterSpaceOut"];
export type ParameterSpaceRequest = Schemas["ParameterSpaceIn"];
export type ParameterAxis = Schemas["ParameterAxisOut"];
export type Tone = "neutral" | "good" | "warning";

/** Methodology notes of SPP (ADR-0064): the space and what hitting its best adds. */
export const SPACE_NOTES = { space: "parameter_space", gap: "parameter_space_gap" } as const;

/** Where a number of the strategy is written, by the first part of its name. */
export const BLOCKS = ["entry", "exit", "short_entry", "short_exit", "risk", "sizing", "regime"] as const;
export type Block = (typeof BLOCKS)[number];

/** How a space reads: a positive median earns without its numbers picked for being good. */
export function spaceTone(data: ParameterSpace): Tone {
  if (!data.spread) return "neutral";
  return data.spread.median > 0 ? "good" : "warning";
}

/** The key of what a space says: empty, unmeasured, or the sign of its median. */
export function spaceVerdict(data: ParameterSpace): "empty" | "unmeasured" | "positive" | "negative" {
  if (data.axes.length === 0) return "empty";
  if (!data.spread) return "unmeasured";
  return data.spread.median > 0 ? "positive" : "negative";
}

/** The two terms of a cross or a comparison, as a name writes them. */
export type Leg = "a" | "b";

/**
 * A number's name split for reading: its block, the condition's place in it (from 1), the
 * term of a cross or comparison it belongs to and the rest (`entry.0.b.SMA.window` → entry,
 * 1, b, `SMA · window`). A block it does not know keeps the whole name.
 */
export function axisParts(name: string): { block: Block | null; position: number | null; leg: Leg | null; rest: string } {
  const [first = "", ...others] = name.split(".");
  if (!(BLOCKS as readonly string[]).includes(first)) return { block: null, position: null, leg: null, rest: name };
  const block = first as Block;
  const index = Number(others[0]);
  if (others.length > 1 && others[0] !== "" && Number.isInteger(index)) {
    const [term, ...rest] = others.slice(1);
    if ((term === "a" || term === "b") && rest.length > 0) return { block, position: index + 1, leg: term, rest: rest.join(" · ") };
    return { block, position: index + 1, leg: null, rest: others.slice(1).join(" · ") };
  }
  return { block, position: null, leg: null, rest: others.join(" · ") };
}

/**
 * Equal-width bins of the measured Sharpe ratios, for a histogram: about the square root of
 * their count, between 5 and 20. A combination that never traded has none and is left out.
 * Every value lands in a bin (the last one is closed); one value repeated makes one bin.
 * `include` widens the range without being counted, so that a value marked on the histogram
 * (a strategy against its null) falls inside a bin and not past the last one.
 */
export function sharpeBins(sharpes: (number | null)[], include: number[] = []): { lower: number; upper: number; count: number }[] {
  const measured = sharpes.filter((value): value is number => value !== null && Number.isFinite(value));
  if (measured.length === 0) return [];
  const bounds = [...measured, ...include.filter((value) => Number.isFinite(value))];
  const low = Math.min(...bounds);
  const high = Math.max(...bounds);
  if (high - low < 1e-12) return [{ lower: low - 0.05, upper: high + 0.05, count: measured.length }];
  const count = Math.min(20, Math.max(5, Math.ceil(Math.sqrt(measured.length))));
  const width = (high - low) / count;
  const bins = Array.from({ length: count }, (_, i) => ({ lower: low + i * width, upper: low + (i + 1) * width, count: 0 }));
  for (const value of measured) {
    const bin = bins[Math.min(count - 1, Math.floor((value - low) / width))];
    if (bin) bin.count += 1;
  }
  return bins;
}

/** A number of the strategy as it is written: whole ones without decimals. */
export function axisValue(value: number | null | undefined, integer: boolean, format: (value: number | null, digits: number) => string): string {
  if (value === null || value === undefined) return format(null, 0);
  return format(value, integer ? 0 : Math.abs(value) < 1 ? 3 : 2);
}
