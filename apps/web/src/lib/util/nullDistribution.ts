/**
 * A strategy against its null distribution (ADR-0053): the Sharpe ratio of each shuffle of its
 * history, binned for a histogram that marks where the strategy itself landed, and the figures
 * read off it.
 */

export interface Bin {
  lower: number;
  upper: number;
  count: number;
}

/** A percentile from 0 to 100, rounded down: a strategy some shuffle beat never reads as 100. */
export function percentileRank(percentile: number): number {
  return Math.floor(percentile * 100 + 1e-9);
}

/** How many bins a null of `n` shuffles gets: about its square root, from 8 to 30. */
export function binCount(n: number): number {
  return Math.min(30, Math.max(8, Math.round(Math.sqrt(n))));
}

/**
 * The null's Sharpe ratios in equal bins that also span the strategy's own, so that its marker
 * falls inside the chart. Empty when no shuffle traded.
 */
export function nullBins(values: readonly number[], observed: number | null | undefined, count = binCount(values.length)): Bin[] {
  if (values.length === 0) return [];
  const all = observed == null ? values : [...values, observed];
  const low = Math.min(...all);
  const high = Math.max(...all);
  if (high === low) return [{ lower: low - 0.5, upper: high + 0.5, count: values.length }];
  const width = (high - low) / count;
  const bins: Bin[] = Array.from({ length: count }, (_, i) => ({
    lower: low + i * width,
    upper: i === count - 1 ? high : low + (i + 1) * width,
    count: 0,
  }));
  for (const value of values) {
    const bin = bins[Math.min(count - 1, Math.floor((value - low) / width))];
    if (bin) bin.count += 1;
  }
  return bins;
}

/** The `q` quantile of a sorted null, interpolated as NumPy does by default; `null` if empty. */
export function quantile(sorted: readonly number[], q: number): number | null {
  if (sorted.length === 0) return null;
  const position = (sorted.length - 1) * q;
  const below = Math.floor(position);
  const lower = sorted[below] as number;
  const upper = sorted[Math.min(sorted.length - 1, below + 1)] as number;
  return lower + (upper - lower) * (position - below);
}
