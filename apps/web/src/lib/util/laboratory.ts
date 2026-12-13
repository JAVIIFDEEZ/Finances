/**
 * The Laboratory (ADR-0060, ADR-0076, ADR-0077): what its screens decide, as pure functions. A
 * search runs as a background job; every search that ends is recorded, and the next one of the
 * same market is deflated by its trials too. A watched market is searched again every night.
 */

import type { Schemas } from "@/lib/api/client";

type Laboratory = Schemas["LaboratoryOut"];
export type LaboratoryRequest = Schemas["LaboratoryIn"];
export type SearchFamily = Schemas["SearchFamilyOut"];
export type Search = Schemas["SearchOut"];
export type Watch = Schemas["WatchOut"];
export type WatchRequest = Schemas["WatchIn"];

export const PRESETS = ["fast", "balanced", "thorough"] as const;
export type Preset = (typeof PRESETS)[number];
export const DIRECTIONS = ["long", "short", "both"] as const;
export type Direction = (typeof DIRECTIONS)[number];

/** The frequency the screen searches (the API's default). */
export const FREQUENCY = "1d";
/** The largest seed the form takes: the largest integer a browser keeps exactly. */
export const MAX_SEED = Number.MAX_SAFE_INTEGER;
/** Seeds drawn when the form leaves it empty: any of them, recorded with the search. */
const DRAWN_SEEDS = 2 ** 31;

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

/** The symbol a market's searches are counted under, as the API writes it: trimmed, in capitals. */
export function familySymbol(symbol: string): string {
  return symbol.trim().toUpperCase();
}

/** The earlier searches of the market typed, if any: what the next search adds to its N. */
export function familyOf(families: readonly SearchFamily[], symbol: string, frequency: string = FREQUENCY): SearchFamily | undefined {
  const wanted = familySymbol(symbol);
  return families.find((family) => family.symbol === wanted && family.frequency === frequency);
}

/** What the form holds, as typed. */
export interface LaboratoryForm {
  symbol: string;
  preset: Preset;
  direction: Direction;
  /** Empty: a seed is drawn, so that searching again explores anew. */
  seed: string;
  profile: string;
  commission: string;
  initialCapital: number;
}

export const LABORATORY_DEFAULTS: LaboratoryForm = {
  symbol: "SAN.MC",
  preset: "fast",
  direction: "long",
  seed: "",
  profile: "",
  commission: "",
  initialCapital: 10_000,
};

export type LaboratoryProblem = "symbol" | "capital" | "commission" | "seed";

/** A number typed in the form: `null` when left empty. */
function typed(text: string): number | null {
  return text.trim() === "" ? null : Number(text);
}

/** Why the form cannot be sent, as message keys; none when it can. */
export function laboratoryProblems(form: LaboratoryForm): LaboratoryProblem[] {
  const problems: LaboratoryProblem[] = [];
  const commission = typed(form.commission);
  const seed = typed(form.seed);
  if (!form.symbol.trim()) problems.push("symbol");
  if (!Number.isFinite(form.initialCapital) || form.initialCapital <= 0) problems.push("capital");
  if (commission !== null && (!Number.isFinite(commission) || commission < 0)) problems.push("commission");
  if (seed !== null && (!Number.isInteger(seed) || seed < 0 || seed > MAX_SEED)) problems.push("seed");
  return problems;
}

/**
 * The search to queue. Without a seed one is drawn: the same seed searches the same
 * strategies again, and the registry would count them twice for nothing.
 */
export function laboratoryRequest(form: LaboratoryForm, draw: () => number = Math.random): LaboratoryRequest {
  return {
    symbol: familySymbol(form.symbol),
    preset: form.preset,
    direction: form.direction,
    seed: typed(form.seed) ?? Math.floor(draw() * DRAWN_SEEDS),
    profile: form.profile || null,
    commission_bps: typed(form.commission),
    initial_capital: form.initialCapital,
  };
}

/** Why the form cannot be watched: as for a search, but the seed does not count (each night draws one). */
export function watchProblems(form: LaboratoryForm): LaboratoryProblem[] {
  return laboratoryProblems(form).filter((problem) => problem !== "seed");
}

/** The market to watch: the search the form describes, without its seed (ADR-0077). */
export function watchRequest(form: LaboratoryForm): WatchRequest {
  return {
    symbol: familySymbol(form.symbol),
    preset: form.preset,
    direction: form.direction,
    profile: form.profile || null,
    commission_bps: typed(form.commission),
    initial_capital: form.initialCapital,
  };
}

/**
 * How long past its night a watch may stay unlaunched before the screen warns. A night
 * launches within seconds of its hour while a worker runs; a retried one, within minutes.
 */
export const NIGHT_PATIENCE_MS = 60 * 60 * 1000;

/**
 * Whether a watch's night is long past and nothing launched it: no worker is running, or its
 * queue was lost. Watching the market again queues its night once more.
 */
export function nightOverdue(watch: Pick<Watch, "next_night">, now: Date = new Date()): boolean {
  return now.getTime() - new Date(watch.next_night).getTime() > NIGHT_PATIENCE_MS;
}

/** The request that watches a market again with the parameters it is watched with. */
export function rewatchRequest(watch: Watch): WatchRequest {
  return {
    symbol: watch.symbol,
    frequency: watch.frequency,
    preset: watch.preset,
    direction: watch.direction,
    profile: watch.profile,
    taxable: watch.taxable,
    commission_bps: watch.commission_bps,
    minimum_commission: watch.minimum_commission,
    slippage_bps: watch.slippage_bps,
    initial_capital: watch.initial_capital,
  };
}

/** The hour of every night, as the API gives it (`HH:MM:SS`, UTC), without its seconds. */
export function nightlyHour(nightlyAt: string): string {
  return nightlyAt.slice(0, 5);
}

/** A candidate against the luck of its search: its Sharpe ratio and the bar at its N (ADR-0053). */
export interface LuckCandidate {
  hash: string;
  /** Trials made when it was judged: the N its bar was set by. */
  trials: number;
  /** Its per-period Sharpe ratio. */
  sharpe: number;
  /** The best per-period Sharpe ratio expected of `trials` strategies without edge. */
  bar: number;
  /** Whether its Sharpe ratio clears that bar: the search alone does not explain it. */
  clears: boolean;
}

/** The candidates the gate deflated, in the order it judged them; one without a Sharpe ratio is left out. */
export function luckCandidates(gated: Laboratory["gated"]): LuckCandidate[] {
  return gated.flatMap((candidate) => {
    const deflated = candidate.deflated;
    if (!deflated) return [];
    return [{ hash: candidate.definition_hash, trials: deflated.trials, sharpe: deflated.sharpe, bar: deflated.threshold, clears: deflated.sharpe > deflated.threshold }];
  });
}

/** Below this margin a near miss is grazing the line (CryptoWorld's 5 %). */
export const GRAZING = 0.05;

export type NearMissObstacle = Schemas["NearMissOut"]["obstacle"];

/** A rejected candidate that one obstacle alone kept from robust (ADR-0078). */
export interface NearMissRow {
  hash: string;
  obstacle: NearMissObstacle;
  /** What it measured: its score or its PBO; `null` for its instability. */
  observed: number | null;
  /** What robust asks: the policy's score, or the highest PBO that does not cap it. */
  required: number | null;
  /** The gap over the threshold, comparable between obstacles; `null` without a scale. */
  ratio: number | null;
  /** Whether it fell short by less than {@link GRAZING}. */
  grazing: boolean;
}

/** The near misses of a search, closest first; those without a scale (instability) last. */
export function nearMisses(gated: Laboratory["gated"]): NearMissRow[] {
  const rows = gated.flatMap((candidate) => {
    const miss = candidate.near_miss;
    if (!miss) return [];
    const ratio = miss.gap_ratio ?? null;
    return [{
      hash: candidate.definition_hash,
      obstacle: miss.obstacle,
      observed: miss.observed ?? null,
      required: miss.required ?? null,
      ratio,
      grazing: ratio !== null && ratio < GRAZING,
    }];
  });
  return rows.sort((a, b) => Number(a.ratio === null) - Number(b.ratio === null) || (a.ratio ?? 0) - (b.ratio ?? 0));
}

/** A strategy no other the search scored beats on all three objectives at once (ADR-0059). */
export interface FrontierRow {
  hash: string;
  /** Its score in the search. */
  fitness: number;
  /** Mean annualised Sharpe ratio of its walk-forward's tests. */
  sharpe: number;
  /** Worst drawdown on the history searched: a non-positive fraction. */
  drawdown: number;
  /** What its Sharpe ratio lost out of sample. */
  gap: number;
  /** Whether the gate tested it. */
  gated: boolean;
}

/** The frontier of a search, best out-of-sample Sharpe first; a result kept before it has none. */
export function frontierRows(data: Pick<Laboratory, "frontier">): FrontierRow[] {
  const rows = (data.frontier ?? []).map((point) => ({
    hash: point.definition_hash,
    fitness: point.fitness,
    sharpe: point.out_of_sample,
    drawdown: point.max_drawdown,
    gap: point.overfit_gap,
    gated: point.gated,
  }));
  return rows.sort((a, b) => b.sharpe - a.sharpe || a.hash.localeCompare(b.hash));
}

type Significance = Schemas["SignificanceOut"];

/** A row of the book on the holdout: a member alone, or the members held together. */
export interface BookLine {
  kind: "member" | "equal" | "hrp";
  /** The member's `definition_hash`; `null` for the two portfolios. */
  hash: string | null;
  /** The member's score in the search. */
  fitness: number | null;
  /** The member's share of the capital by risk parity and in equal parts (`null`: no portfolio). */
  hrpWeight: number | null;
  equalWeight: number | null;
  totalReturn: number;
  drawdown: number;
  /** Its Sharpe ratio on the holdout with its interval, PSR and minimum track record. */
  significance: Significance;
  /** A portfolio's effective number of bets (`1 / Σw²`); `null` for a member. */
  effectiveBets: number | null;
  /** A portfolio's diversification ratio on the history searched; `null` for a member or unmeasured. */
  diversification: number | null;
}

export interface BookView {
  /** Members, then the equal-weight portfolio and the risk-parity one, if there are. */
  lines: BookLine[];
  members: string[];
  variants: { hash: string; of: string; correlation: number }[];
  /** The members' correlations in the search, labelled by their short hashes (two or more). */
  correlation: { labels: string[]; values: (number | null)[][] } | null;
  threshold: number;
  unmeasured: number;
  /** The bars of the holdout every line is measured on (`null` with no line). */
  bars: number | null;
  /** The level of the Sharpe ratios' intervals. */
  confidence: number;
  /** No line's interval is wholly above zero: the holdout tells none of them from luck. */
  undistinguished: boolean;
}

/** The book of a search (ADR-0079); `null` in a result kept before it was published. */
export function bookView(data: Pick<Laboratory, "book">): BookView | null {
  const book = data.book;
  if (!book) return null;
  const weight = (held: typeof book.equal, index: number) => held?.weights[index] ?? null;
  const portfolio = (kind: "equal" | "hrp", held: typeof book.equal): BookLine[] =>
    held
      ? [
          {
            kind,
            hash: null,
            fitness: null,
            hrpWeight: null,
            equalWeight: null,
            totalReturn: held.holdout.total_return,
            drawdown: held.holdout.max_drawdown,
            significance: held.holdout.significance,
            effectiveBets: held.effective_bets,
            diversification: held.diversification,
          },
        ]
      : [];
  const members: BookLine[] = book.members.map((member, index) => ({
    kind: "member",
    hash: member.definition_hash,
    fitness: member.fitness,
    hrpWeight: weight(book.hrp, index),
    equalWeight: weight(book.equal, index),
    totalReturn: member.holdout.total_return,
    drawdown: member.holdout.max_drawdown,
    significance: member.holdout.significance,
    effectiveBets: null,
    diversification: null,
  }));
  const lines = [...members, ...portfolio("equal", book.equal), ...portfolio("hrp", book.hrp)];
  const hashes = book.members.map((member) => member.definition_hash);
  const first = lines[0]?.significance;
  return {
    lines,
    members: hashes,
    variants: book.variants.map((variant) => ({ hash: variant.definition_hash, of: variant.of, correlation: variant.correlation })),
    correlation: hashes.length >= 2 ? { labels: hashes.map((hash) => hash.slice(0, 12)), values: book.correlation } : null,
    threshold: book.threshold,
    unmeasured: book.unmeasured,
    bars: first?.bars ?? null,
    confidence: first?.confidence ?? 0.95,
    undistinguished: lines.length > 0 && lines.every((line) => !line.significance.excludes_zero),
  };
}
