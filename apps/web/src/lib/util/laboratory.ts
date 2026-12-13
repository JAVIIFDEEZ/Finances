import type { Schemas } from "@/lib/api/client";

type Laboratory = Schemas["LaboratoryOut"];

/** What a search's gate was deflated by (ADR-0076): its own trials and its market's before it. */
export interface Trials {
  /** Strategies this search backtested. */
  tried: number;
  /** Strategies the earlier searches of the same symbol and frequency had tried. */
  prior: number;
  /** The N of the deflated Sharpe ratio: the two together. */
  deflatedBy: number;
}

/**
 * The trials of a search. A result kept before the registry of searches existed has neither
 * `prior_tried` nor `deflated_by`: it was deflated by its own trials only.
 */
export function searchTrials(data: Pick<Laboratory, "tried"> & Partial<Pick<Laboratory, "prior_tried" | "deflated_by">>): Trials {
  const prior = data.prior_tried ?? 0;
  return { tried: data.tried, prior, deflatedBy: data.deflated_by ?? data.tried + prior };
}
