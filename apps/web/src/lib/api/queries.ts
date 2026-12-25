/**
 * Data hooks: one per API capability, cached by TanStack Query.
 *
 * Analyses are deterministic for a given request (seeded Monte Carlo included), so they are
 * cached by their request body. While a new request runs, the previous result stays on
 * screen (`placeholderData: keepPreviousData`): refetches keep the frame.
 */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError, unwrap, type Schemas } from "@/lib/api/client";
import type { Locale } from "@/lib/i18n/messages";
import { refetchEvery, type JobDetail } from "@/lib/util/jobs";

const MINUTE = 60_000;

export type Interval = Schemas["Frequency"];

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: async () => unwrap(await api.GET("/health/ready")),
    // While the API is down, look again every few seconds: the screens recover by themselves.
    refetchInterval: (query) => (query.state.status === "error" ? 5_000 : MINUTE),
    retry: 1,
  });
}

export function useProviders() {
  return useQuery({
    queryKey: ["providers"],
    queryFn: async () => unwrap(await api.GET("/api/v1/providers")),
    staleTime: 10 * MINUTE,
  });
}

export function useModules(language: Locale) {
  return useQuery({
    queryKey: ["modules", language],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/modules", { params: { query: { language } } })),
    staleTime: 10 * MINUTE,
  });
}

export function useMethodology(language: Locale) {
  return useQuery({
    queryKey: ["methodology", language],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/methodology", { params: { query: { language } } })),
    staleTime: 10 * MINUTE,
  });
}

/** How the robustness verdict was calibrated (ADR-0058): reference data, fixed per release. */
export function useCalibration() {
  return useQuery({
    queryKey: ["methodology", "calibration"],
    queryFn: async () => unwrap(await api.GET("/api/v1/methodology/calibration")),
    staleTime: 60 * MINUTE,
  });
}

export function useBars(symbol: string, interval: Interval, start: string | null) {
  return useQuery({
    queryKey: ["bars", symbol, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/bars", {
          params: { query: { symbol, interval, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
  });
}

export function useFlow(symbol: string, interval: Interval, start: string | null) {
  return useQuery({
    queryKey: ["flow", symbol, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/flow", {
          params: { query: { symbol, interval, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

export function useTechnical(symbol: string, interval: Interval, start: string | null) {
  return useQuery({
    queryKey: ["technical", symbol, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/technical", {
          params: { query: { symbol, interval, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** The card of ``symbol``: what each pillar of its asset class says (ADR-0040). */
export function useCard(symbol: string) {
  return useQuery({
    queryKey: ["card", symbol],
    queryFn: async () => unwrap(await api.GET("/api/v1/market/card", { params: { query: { symbol } } })),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/**
 * The statements of ``symbol``'s issuer by fiscal period, each dated by when it became public,
 * with its ratios (ADR-0082). A fund, an index or a coin has none: a 404, not retried.
 */
export function useFundamentals(symbol: string, period: Schemas["FundamentalsOut"]["period"]) {
  return useQuery({
    queryKey: ["fundamentals", symbol, period],
    queryFn: async () => unwrap(await api.GET("/api/v1/market/fundamentals", { params: { query: { symbol, period } } })),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/**
 * Who ``symbol``'s issuer is and its latest ``filings`` (ADR-0086): a snapshot of its source.
 * A 404 when no source knows the issuer (an index, a coin), not retried.
 */
export function useProfile(symbol: string, filings = 40) {
  return useQuery({
    queryKey: ["profile", symbol, filings],
    queryFn: async () => unwrap(await api.GET("/api/v1/market/profile", { params: { query: { symbol, filings } } })),
    enabled: symbol.length > 0,
    staleTime: 60 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/**
 * The valuation multiples of ``symbol``'s issuer on each session of the last ``years``, with
 * only what was public then, and where the last session stands (ADR-0083). A 404 when it has
 * no accounts (a fund, an index, a coin), not retried.
 */
export function useValuation(symbol: string, years: number, sharesPerUnit = 1) {
  return useQuery({
    queryKey: ["valuation", symbol, years, sharesPerUnit],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/market/valuation", { params: { query: { symbol, years, shares_per_unit: sharesPerUnit } } })),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** The signal panel and the trend of ``symbol`` on several timeframes (ADR-0038). */
export function useConfluence(symbol: string, frames: readonly Schemas["FrameOut"]["frequency"][]) {
  return useQuery({
    queryKey: ["confluence", symbol, frames.join(",")],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/confluence", {
          params: { query: { symbol, frame: [...frames] } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** Support and resistance, divergences and Fibonacci levels of ``symbol`` (ADR-0036). */
export function useStructure(symbol: string, interval: Interval, start: string | null) {
  return useQuery({
    queryKey: ["structure", symbol, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/structure", {
          params: { query: { symbol, interval, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** Price patterns of ``symbol`` (ADR-0035): counts, last bars and every occurrence. */
export function usePatterns(symbol: string, interval: Interval, start: string | null) {
  return useQuery({
    queryKey: ["patterns", symbol, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/patterns", {
          params: { query: { symbol, interval, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** The funding of a perpetual swap on one venue (``null``: the platform's up-to-date default). */
export function useFunding(swap: string | null, start: string | null, venue: string | null = null) {
  return useQuery({
    queryKey: ["funding", swap, start, venue],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/holding-rates", {
          params: { query: { symbol: swap ?? "", kind: "funding", start: start ?? undefined, venue: venue ?? undefined } },
        }),
      ),
    enabled: swap !== null,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/**
 * The venues that serve the funding (``holding_rates``) or the positioning of ``symbol``, in
 * the order the platform asks them: pickers list these instead of a fixed set.
 */
export function useVenues(symbol: string | null, dataset: "holding_rates" | "positioning" | "book_depth" | "trades") {
  return useQuery({
    queryKey: ["venues", symbol, dataset],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/market/venues", { params: { query: { symbol: symbol ?? "", dataset } } })),
    enabled: symbol !== null,
    staleTime: 60 * MINUTE,
  });
}

/**
 * The last minutes of a pair's trades, read as bars, session VWAP and large prints (ADR-0073).
 * The window ends where the minute started, so it moves on its own: it is read again each
 * minute while the screen is open.
 */
export function useTape(symbol: string | null, venue: string | null, minutes: number, threshold: { percentile?: number; min_notional?: number }) {
  return useQuery({
    queryKey: ["tape", symbol, venue, minutes, threshold],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/trades", {
          params: { query: { symbol: symbol ?? "", venue: venue ?? undefined, minutes, recent: 20, ...threshold } },
        }),
      ),
    enabled: symbol !== null && venue !== null,
    placeholderData: keepPreviousData,
    staleTime: MINUTE,
    refetchInterval: MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** Open interest and long/short ratios of a perpetual swap on one venue (ADR-0042). */
export function usePositioning(swap: string | null, venue: string | null, interval: "1h" | "4h" | "1d", start: string) {
  return useQuery({
    queryKey: ["positioning", swap, venue, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/positioning", {
          params: { query: { symbol: swap ?? "", venue: venue ?? undefined, interval, start } },
        }),
      ),
    enabled: swap !== null && venue !== null,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** Depth of the order book of a perpetual swap within bands around its price (ADR-0044). */
export function useBookDepth(swap: string | null, venue: string | null, interval: "1h" | "4h" | "1d", start: string) {
  return useQuery({
    queryKey: ["book-depth", swap, venue, interval, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/book-depth", {
          params: { query: { symbol: swap ?? "", venue: venue ?? undefined, interval, start } },
        }),
      ),
    enabled: swap !== null && venue !== null,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** The crypto market as its source last computed it: size, change and dominance (ADR-0045). */
export function useMarketSnapshot(currency: "USD" | "EUR") {
  return useQuery({
    queryKey: ["market-snapshot", currency],
    queryFn: async () => unwrap(await api.GET("/api/v1/market/snapshot", { params: { query: { currency } } })),
    staleTime: 5 * MINUTE,
    placeholderData: keepPreviousData,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** The largest crypto assets by capitalisation, as last ranked. */
export function useMarketCaps(currency: "USD" | "EUR", top: number) {
  return useQuery({
    queryKey: ["market-caps", currency, top],
    queryFn: async () => unwrap(await api.GET("/api/v1/market/caps", { params: { query: { currency, top } } })),
    staleTime: 5 * MINUTE,
    placeholderData: keepPreviousData,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** An economic series (``FNG``, the €STR...) from ``start``; disabled with an empty id. */
export function useEconomic(seriesId: string, start: string | null) {
  return useQuery({
    queryKey: ["economic", seriesId, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/economic/series", {
          params: { query: { series_id: seriesId, start: start ?? undefined } },
        }),
      ),
    enabled: seriesId.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 30 * MINUTE,
    retry: (count, error) => !isNotFound(error) && count < 2,
  });
}

/** Whether the API answered that the data does not exist (nothing to retry). */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

export function useComparison(request: Schemas["CompareRequest"] | null) {
  return useQuery({
    queryKey: ["compare", request],
    queryFn: async () =>
      unwrap(await api.POST("/api/v1/market/compare", { body: request as Schemas["CompareRequest"] })),
    enabled: request !== null && request.symbols.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
  });
}

export function useQuality(symbol: string, start: string | null) {
  return useQuery({
    queryKey: ["quality", symbol, start],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/market/quality", {
          params: { query: { symbol, start: start ?? undefined } },
        }),
      ),
    enabled: symbol.length > 0,
    staleTime: 10 * MINUTE,
  });
}

export function useRiskFree(currency: string, start: string) {
  return useQuery({
    queryKey: ["risk-free", currency, start],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/rates/risk-free", { params: { query: { currency, start } } })),
    staleTime: 30 * MINUTE,
  });
}

export function useAnalytics(portfolio: Schemas["PortfolioIn"] | null) {
  return useQuery({
    queryKey: ["analytics", portfolio],
    queryFn: async () =>
      unwrap(
        await api.POST("/api/v1/portfolios/analytics", {
          body: portfolio as Schemas["PortfolioIn"],
        }),
      ),
    enabled: portfolio !== null,
    placeholderData: keepPreviousData,
    staleTime: 5 * MINUTE,
  });
}

export function useSimulation(request: Schemas["SimulationIn"] | null) {
  return useQuery({
    queryKey: ["simulation", request],
    queryFn: async () =>
      unwrap(await api.POST("/api/v1/simulations", { body: request as Schemas["SimulationIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

export function useOptimization(request: Schemas["OptimizationIn"] | null) {
  return useQuery({
    queryKey: ["optimization", request],
    queryFn: async () =>
      unwrap(await api.POST("/api/v1/optimizations", { body: request as Schemas["OptimizationIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

export function usePlan(request: Schemas["PlanIn"] | null) {
  return useQuery({
    queryKey: ["plan", request],
    queryFn: async () => unwrap(await api.POST("/api/v1/plans", { body: request as Schemas["PlanIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

// ── Saved portfolios ─────────────────────────────────────────────────

const SAVED = ["saved-portfolios"] as const;

/** Which problem of the API an error is (the fragment of its `type`), if it is one. */
export function problemKind(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.problem === null) return null;
  return error.problem.type.split("#").pop() ?? null;
}

export function useSavedPortfolios() {
  return useQuery({
    queryKey: SAVED,
    queryFn: async () => unwrap(await api.GET("/api/v1/portfolios", { params: { query: { limit: 200 } } })),
    // Without a database there is nothing to retry: the screen explains it instead.
    retry: (failures, error) => problemKind(error) !== "persistence-not-configured" && failures < 1,
    staleTime: MINUTE,
  });
}

/** Save a portfolio: a new record, or a new version of the one read at `saved.version`. */
export function useSavePortfolio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ portfolio, saved }: { portfolio: Schemas["PortfolioIn"]; saved: { id: string; version: number } | null }) =>
      saved === null
        ? unwrap(await api.POST("/api/v1/portfolios", { body: portfolio }))
        : unwrap(
            await api.PUT("/api/v1/portfolios/{portfolio_id}", {
              params: { path: { portfolio_id: saved.id }, header: { "if-match": `"${saved.version}"` } },
              body: portfolio,
            }),
          ),
    onSettled: () => client.invalidateQueries({ queryKey: SAVED }),
  });
}

export function useDeleteSavedPortfolio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, version }: { id: string; version: number }) => {
      const result = await api.DELETE("/api/v1/portfolios/{portfolio_id}", {
        params: { path: { portfolio_id: id }, header: { "if-match": `"${version}"` } },
      });
      if (!result.response.ok) unwrap(result);
    },
    onSettled: () => client.invalidateQueries({ queryKey: SAVED }),
  });
}

// ── Background jobs (ADR-0046) ───────────────────────────────────────

const JOBS = ["jobs"] as const;

/** Without a database there is nothing to retry: the screens explain it instead. */
const retryUnlessUnconfigured = (failures: number, error: unknown) =>
  problemKind(error) !== "persistence-not-configured" && failures < 1;

/** What the worker last saw of each data source (ADR-0047), read again every minute. */
export function useSources() {
  return useQuery({
    queryKey: ["sources"],
    queryFn: async () => unwrap(await api.GET("/api/v1/sources")),
    retry: retryUnlessUnconfigured,
    refetchInterval: MINUTE,
  });
}

/** The owner's jobs, read again every second while any of them has not finished. */
export function useJobs() {
  return useQuery({
    queryKey: JOBS,
    queryFn: async () => unwrap(await api.GET("/api/v1/jobs", { params: { query: { limit: 50 } } })),
    retry: retryUnlessUnconfigured,
    refetchInterval: (query) => refetchEvery(query.state.data?.items),
  });
}

/** One job with its parameters and result, read again every second until it finishes. */
export function useJob(id: string | null) {
  return useQuery({
    queryKey: [...JOBS, id],
    queryFn: async () => unwrap(await api.GET("/api/v1/jobs/{job_id}", { params: { path: { job_id: id as string } } })),
    enabled: id !== null,
    retry: retryUnlessUnconfigured,
    refetchInterval: (query) => (query.state.data ? refetchEvery([query.state.data]) : false),
  });
}

/** Queue a simulation larger than a request allows; the answer is the job, queued. */
export function useSubmitSimulationJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["SimulationIn"]) =>
      unwrap(await api.POST("/api/v1/jobs/simulations", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: id } } })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

export function useDeleteJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const result = await api.DELETE("/api/v1/jobs/{job_id}", { params: { path: { job_id: id } } });
      if (!result.response.ok) unwrap(result);
    },
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

// ── Backtests (ADR-0050, ADR-0051) ──────────────────────────────────

export function useBacktest(request: Schemas["BacktestIn"] | null) {
  return useQuery({
    queryKey: ["backtest", request],
    queryFn: async () => unwrap(await api.POST("/api/v1/backtests", { body: request as Schemas["BacktestIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

/** What copying a leader's trades would have earned (ADR-0062); nothing runs without a request. */
export function useCopy(request: Schemas["CopyIn"] | null) {
  return useQuery({
    queryKey: ["copy", request],
    queryFn: async () => unwrap(await api.POST("/api/v1/backtests/copy", { body: request as Schemas["CopyIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

/** Two to four strategies on the same bars, compared in pairs (ADR-0080); nothing runs without a request. */
export function useStrategyComparison(request: Schemas["CompareStrategiesIn"] | null) {
  return useQuery({
    queryKey: ["strategy-comparison", request],
    queryFn: async () => unwrap(await api.POST("/api/v1/backtests/compare", { body: request as Schemas["CompareStrategiesIn"] })),
    enabled: request !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

/** Queue a backtest; the answer is the job, queued. */
export function useSubmitBacktestJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["BacktestIn"]) => unwrap(await api.POST("/api/v1/jobs/backtests", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

/** Queue every robustness control of a strategy (ADR-0055); the answer is the job, queued. */
export function useSubmitRobustnessJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["RobustnessIn"]) => unwrap(await api.POST("/api/v1/jobs/robustness", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

/** Queue the direction model on a symbol (ADR-0069); its call on the latest bar is kept. */
export function useSubmitDirectionJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["DirectionIn"]) => unwrap(await api.POST("/api/v1/jobs/directions", { body: request })),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: JOBS });
      void client.invalidateQueries({ queryKey: PREDICTIONS });
    },
  });
}

// ── The record of predictions (ADR-0070, ADR-0071) ──────────────────

const PREDICTIONS = ["predictions"] as const;

/** The owner's latest direction calls with their outcomes, read again every minute. */
export function usePredictions(symbol: string | undefined, limit: number) {
  return useQuery({
    queryKey: [...PREDICTIONS, "history", symbol ?? null, limit],
    queryFn: async () => unwrap(await api.GET("/api/v1/predictions", { params: { query: { symbol, limit } } })),
    retry: retryUnlessUnconfigured,
    refetchInterval: MINUTE,
    placeholderData: keepPreviousData,
  });
}

/** What the owner's live calls are worth: hits against their promise, coverage and drift. */
export function useTrackRecord(symbol: string | undefined) {
  return useQuery({
    queryKey: [...PREDICTIONS, "track-record", symbol ?? null],
    queryFn: async () => unwrap(await api.GET("/api/v1/predictions/track-record", { params: { query: { symbol } } })),
    retry: retryUnlessUnconfigured,
    refetchInterval: MINUTE,
    placeholderData: keepPreviousData,
  });
}

export function useSubmitRetestsJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["RetestsIn"]) => unwrap(await api.POST("/api/v1/jobs/retests", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

export function useSubmitParameterSpaceJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["ParameterSpaceIn"]) => unwrap(await api.POST("/api/v1/jobs/parameter-space", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

export function useSubmitConvictionJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["ConvictionIn"]) => unwrap(await api.POST("/api/v1/jobs/conviction", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

// ── Incubation (ADR-0074, ADR-0075) ─────────────────────────────────

const INCUBATIONS = ["incubations"] as const;

/** The owner's incubations, newest first. */
export function useIncubations() {
  return useQuery({
    queryKey: INCUBATIONS,
    queryFn: async () => unwrap(await api.GET("/api/v1/incubations")),
    retry: retryUnlessUnconfigured,
  });
}

/**
 * Fix a strategy to incubate: the server stamps the moment. The answer says whether it was
 * fixed now or already was (the clock never restarts: the API answers 200 with the first).
 */
export function useFixIncubation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["IncubationIn"]) => {
      const result = await api.POST("/api/v1/incubations", { body: request });
      return { incubation: unwrap(result), created: result.response.status === 201 };
    },
    onSettled: () => client.invalidateQueries({ queryKey: INCUBATIONS }),
  });
}

/** Queue the verdict of an incubation, on the bars since it was fixed; the answer is the job. */
export function useSubmitIncubationJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => unwrap(await api.POST("/api/v1/jobs/incubation", { body: { incubation_id: id } })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

// ── Portfolio incubation (ADR-0090) ─────────────────────────────────

const PORTFOLIO_INCUBATIONS = ["portfolio-incubations"] as const;

/** The portfolios the owner incubates, newest first. */
export function usePortfolioIncubations() {
  return useQuery({
    queryKey: PORTFOLIO_INCUBATIONS,
    queryFn: async () => unwrap(await api.GET("/api/v1/portfolio-incubations")),
    retry: retryUnlessUnconfigured,
  });
}

/**
 * Fix a portfolio to incubate: the server stamps the moment. The same members and weights
 * fixed again answer with the first (200), its clock untouched.
 */
export function useFixPortfolioIncubation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["PortfolioIncubationIn"]) => {
      const result = await api.POST("/api/v1/portfolio-incubations", { body: request });
      return { portfolio: unwrap(result), created: result.response.status === 201 };
    },
    onSettled: () => client.invalidateQueries({ queryKey: PORTFOLIO_INCUBATIONS }),
  });
}

/** Queue the verdict of a portfolio, on the sessions since it was fixed; the answer is the job. */
export function useSubmitPortfolioIncubationJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => unwrap(await api.POST("/api/v1/jobs/portfolio-incubation", { body: { portfolio_id: id } })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

const LABORATORY_SEARCHES = ["laboratory-searches"] as const;

/** The markets the Laboratory has searched, with their trials, and their recent searches (ADR-0076). */
export function useLaboratorySearches() {
  return useQuery({
    queryKey: LABORATORY_SEARCHES,
    queryFn: async () => unwrap(await api.GET("/api/v1/laboratory/searches")),
    retry: retryUnlessUnconfigured,
  });
}

const SAVED_STRATEGIES = ["laboratory-strategies"] as const;

/** The strategies the Laboratory's searches kept, with what they were judged on (ADR-0087). */
export function useSavedStrategies() {
  return useQuery({
    queryKey: SAVED_STRATEGIES,
    queryFn: async () => unwrap(await api.GET("/api/v1/laboratory/strategies")),
    retry: retryUnlessUnconfigured,
  });
}

/** A saved strategy's dossier (ADR-0088): measured when asked, on bars downloaded afresh. */
export function useStrategyDossier(target: { search: string; hash: string } | null) {
  return useQuery({
    queryKey: ["laboratory-dossier", target?.search, target?.hash],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/laboratory/strategies/{search_id}/{definition_hash}/dossier", {
          params: { path: { search_id: target?.search ?? "", definition_hash: target?.hash ?? "" } },
        }),
      ),
    enabled: target !== null,
    retry: (failures, error) => !["persistence-not-configured", "not-found"].includes(problemKind(error) ?? "") && failures < 1,
    staleTime: MINUTE,
  });
}

/**
 * Saved strategies of several markets held together (ADR-0089): those picked, as
 * `search_id:definition_hash`, or each market's champion without picks. Measured when asked.
 */
export function useChampionPortfolio(picks: readonly string[] | null) {
  return useQuery({
    queryKey: ["laboratory-portfolio", ...(picks ?? [])],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/laboratory/portfolio", { params: { query: { strategy: [...(picks ?? [])] } } })),
    enabled: picks !== null,
    // Nothing to retry without a database, a strategy kept or a portfolio to form.
    retry: (failures, error) => !["persistence-not-configured", "not-found", "invalid-request"].includes(problemKind(error) ?? "") && failures < 1,
    staleTime: MINUTE,
  });
}

/** Queue a Laboratory search: always a job; the worker records it once it ends. */
/** Submit a finished job again, with the same parameters, as a new job of its kind. */
export function useResubmitJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (job: JobDetail) => {
      switch (job.kind) {
        case "simulation":
          return unwrap(await api.POST("/api/v1/jobs/simulations", { body: job.parameters }));
        case "backtest":
          return unwrap(await api.POST("/api/v1/jobs/backtests", { body: job.parameters }));
        case "robustness":
          return unwrap(await api.POST("/api/v1/jobs/robustness", { body: job.parameters }));
        case "retests":
          return unwrap(await api.POST("/api/v1/jobs/retests", { body: job.parameters }));
        case "parameter_space":
          return unwrap(await api.POST("/api/v1/jobs/parameter-space", { body: job.parameters }));
        case "conviction":
          return unwrap(await api.POST("/api/v1/jobs/conviction", { body: job.parameters }));
        case "direction":
          return unwrap(await api.POST("/api/v1/jobs/directions", { body: job.parameters }));
        case "laboratory":
          return unwrap(await api.POST("/api/v1/jobs/laboratory", { body: job.parameters }));
        case "incubation":
          return unwrap(await api.POST("/api/v1/jobs/incubation", { body: { incubation_id: job.parameters.incubation.id } }));
        case "portfolio_incubation":
          return unwrap(await api.POST("/api/v1/jobs/portfolio-incubation", { body: { portfolio_id: job.parameters.portfolio.id } }));
      }
    },
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

export function useSubmitLaboratoryJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["LaboratoryIn"]) => unwrap(await api.POST("/api/v1/jobs/laboratory", { body: request })),
    onSettled: () => client.invalidateQueries({ queryKey: JOBS }),
  });
}

const LABORATORY_WATCHES = ["laboratory-watches"] as const;

/** The markets the Laboratory searches every night, and the hour of their nights (ADR-0077). */
export function useLaboratoryWatches() {
  return useQuery({
    queryKey: LABORATORY_WATCHES,
    queryFn: async () => unwrap(await api.GET("/api/v1/laboratory/watches")),
    retry: retryUnlessUnconfigured,
  });
}

/**
 * Watch a market: the worker searches it every night with a new seed. The answer says whether
 * it was watched now or already was (then its parameters change and its night stays).
 */
export function useWatchMarket() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (request: Schemas["WatchIn"]) => {
      const result = await api.POST("/api/v1/laboratory/watches", { body: request });
      return { watch: unwrap(result), created: result.response.status === 201 };
    },
    onSettled: () => client.invalidateQueries({ queryKey: LABORATORY_WATCHES }),
  });
}

/** Stop watching a market: no more nights; the searches it ran stay in the registry. */
export function useUnwatchMarket() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const result = await api.DELETE("/api/v1/laboratory/watches/{watch_id}", { params: { path: { watch_id: id } } });
      if (!result.response.ok) unwrap(result);
    },
    onSettled: () => client.invalidateQueries({ queryKey: LABORATORY_WATCHES }),
  });
}

export function useCostProfiles() {
  return useQuery({
    queryKey: ["cost-profiles"],
    queryFn: async () => unwrap(await api.GET("/api/v1/cost-profiles")),
    staleTime: Infinity,
  });
}
