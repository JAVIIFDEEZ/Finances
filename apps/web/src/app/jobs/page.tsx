"use client";

import { Ban, Eye, Hourglass, PauseCircle, RotateCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BacktestResult } from "@/components/analysis/backtest";
import { DirectionResult } from "@/components/analysis/direction";
import { IncubationResult } from "@/components/analysis/incubation";
import { LaboratoryResult } from "@/components/analysis/laboratory";
import { ConvictionResult } from "@/components/analysis/conviction";
import { ParameterSpaceResult } from "@/components/analysis/parameterSpace";
import { PortfolioIncubationResult } from "@/components/analysis/portfolioIncubation";
import { RetestsResult } from "@/components/analysis/retests";
import { RobustnessResult } from "@/components/analysis/robustness";
import { SimulationResult } from "@/components/analysis/simulation";
import { useI18n } from "@/components/providers";
import { Badge, Button, Card, PageHeader, ProblemAlert, Skeleton, cn } from "@/components/ui";
import { problemKind, useCancelJob, useDeleteJob, useHealth, useJob, useJobs, useResubmitJob } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { attemptLabel, canCancel, canDelete, isFinished, isPaused, jobErrorKind, periodText, retryHelps, runSeconds, statusTone, waitingForWorker, type BacktestJob, type ConvictionJob, type DirectionJob, type IncubationJob, type Job, type LaboratoryJob, type JobDetail, type ParameterSpaceJob, type PortfolioIncubationJob, type RetestsJob, type RobustnessJob, type SimulationJob } from "@/lib/util/jobs";
import { incubatedLabel } from "@/lib/util/portfolioIncubation";

const STATUS: Record<Job["status"], MessageKey> = {
  queued: "jobs.status.queued",
  running: "jobs.status.running",
  succeeded: "jobs.status.succeeded",
  failed: "jobs.status.failed",
  cancelled: "jobs.status.cancelled",
};

const STAGES: Record<string, MessageKey> = {
  loading: "jobs.stage.loading",
  simulating: "jobs.stage.simulating",
  backtesting: "jobs.stage.backtesting",
  searching: "jobs.stage.searching",
  testing: "jobs.stage.testing",
  modelling: "jobs.stage.modelling",
  summarising: "jobs.stage.summarising",
};

function useStage(): (stage: string | null) => string | null {
  const { t } = useI18n();
  return (stage) => (stage === null ? null : STAGES[stage] ? t(STAGES[stage] as MessageKey) : stage);
}

/** How far a job is: a bar with its percentage while it runs. */
function ProgressBar({ job }: { job: Job }) {
  const { t, fmt } = useI18n();
  const stage = useStage()(job.stage);
  const value = job.progress;
  return (
    <div className="flex flex-col gap-1">
      <div
        role="progressbar"
        aria-label={t("jobs.progress")}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value === null ? undefined : Math.round(value * 100)}
        className="h-1.5 overflow-hidden rounded-full bg-surface-2"
      >
        <div className={cn("h-full rounded-full bg-accent transition-[width]", value === null && "w-1/4 animate-pulse")} style={value === null ? undefined : { width: `${value * 100}%` }} />
      </div>
      <p className="text-xs text-text-2 tabular">
        {stage ?? t("jobs.starting")}
        {value !== null ? ` · ${fmt.percent(value, 0)}` : null}
      </p>
    </div>
  );
}

function JobList({ selected, onSelect }: { selected: string | null; onSelect: (id: string) => void }) {
  const { t, fmt } = useI18n();
  const jobs = useJobs();
  const items = jobs.data?.items ?? [];
  return (
    <Card title={t("jobs.list")} subtitle={t("jobs.listNote")}>
      {jobs.isLoading ? (
        <Skeleton className="h-32" />
      ) : jobs.isError ? (
        <ProblemAlert error={jobs.error} onRetry={() => void jobs.refetch()} />
      ) : items.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">
          {t("jobs.empty")}{" "}
          <Link href="/simulation" className="font-medium text-accent-strong underline-offset-2 hover:underline">
            {t("jobs.emptyLink")}
          </Link>
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-[var(--border)]">
          {items.map((job) => (
            <li
              key={job.id}
              aria-current={job.id === selected ? "true" : undefined}
              className={cn("-mx-2 flex flex-col gap-2 rounded-md px-2 py-3", job.id === selected && "bg-accent-wash")}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium text-text">{t(`jobs.kind.${job.kind}` as MessageKey)}</p>
                  <p className="text-xs text-muted tabular">{fmt.dateTime(job.created_at)}</p>
                </div>
                <Badge tone={statusTone(job.status)}>{t(isPaused(job) ? "jobs.status.paused" : STATUS[job.status])}</Badge>
              </div>
              {!isFinished(job.status) ? <ProgressBar job={job} /> : null}
              <div>
                <Button size="sm" onClick={() => onSelect(job.id)} aria-label={fill(t("jobs.openLabel"), { when: fmt.dateTime(job.created_at) })} aria-pressed={job.id === selected}>
                  <Eye aria-hidden className="size-3.5" />
                  {t("jobs.open")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function simulationRows(job: SimulationJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const parameters = job.parameters;
  return [
    [t("simulation.paths"), fmt.number(parameters.n_paths ?? null, 0)],
    [t("simulation.horizon"), fmt.number(parameters.horizon ?? null, 0)],
    [t("simulation.model"), t(`simulation.model.${parameters.model ?? "gbm"}` as MessageKey)],
    [t("jobs.holdings"), parameters.portfolio.holdings.map((h) => `${h.symbol} ${fmt.percent(h.weight, 0)}`).join(" · ")],
  ];
}

/** The period a job covers, in words: never a bare «… – …» when no date was given. */
function periodOf(parameters: { start?: string | null; end?: string | null }, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): string {
  return periodText(parameters.start, parameters.end, (iso) => fmt.date(iso), {
    all: t("jobs.period.all"),
    since: t("jobs.period.since"),
    until: t("jobs.period.until"),
  });
}

function backtestRows(job: BacktestJob | RobustnessJob | RetestsJob | ParameterSpaceJob | ConvictionJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const parameters = job.parameters;
  const hash = job.kind === "backtest" || job.kind === "parameter_space" || job.kind === "conviction" ? job.result?.definition_hash : job.result?.backtest.definition_hash;
  const strategy = typeof parameters.strategy === "string" ? t(`backtest.strategy.${parameters.strategy}` as MessageKey) : (hash ?? "—");
  const period = periodOf(parameters, t, fmt);
  return [
    [t("backtest.symbol"), parameters.symbol],
    [t("backtest.strategy"), strategy],
    [t("backtest.profile"), parameters.profile ?? t("backtest.profile.default")],
    [t("jobs.period"), period],
  ];
}

function robustnessRows(job: RobustnessJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  return [...backtestRows(job, t, fmt), [t("backtest.preset"), t(`robustness.preset.${job.parameters.preset ?? "balanced"}` as MessageKey)]];
}

function retestsRows(job: RetestsJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  return [...backtestRows(job, t, fmt), [t("retests.noiseRuns"), fmt.number(job.parameters.noise_runs ?? null, 0)]];
}

function parameterSpaceRows(job: ParameterSpaceJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  return [
    ...backtestRows(job, t, fmt),
    [t("space.points"), fmt.number(job.parameters.points ?? null, 0)],
    [t("space.maxCombos"), fmt.number(job.parameters.max_combos ?? null, 0)],
    [t("simulation.seed"), fmt.number(job.parameters.seed ?? null, 0)],
  ];
}

function convictionRows(job: ConvictionJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const parameters = job.parameters;
  const barriers = fill(t("conviction.barriers"), {
    profit: fmt.number(parameters.profit_mult ?? null, 1),
    stop: fmt.number(parameters.stop_mult ?? null, 1),
    horizon: fmt.number(parameters.horizon ?? null, 0),
  });
  return [...backtestRows(job, t, fmt), [t("conviction.barriersLabel"), barriers], [t("simulation.seed"), fmt.number(parameters.seed ?? null, 0)]];
}

function directionRows(job: DirectionJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const parameters = job.parameters;
  const period = periodOf(parameters, t, fmt);
  return [
    [t("backtest.symbol"), parameters.symbol],
    [t("direction.horizon"), fmt.number(parameters.horizon ?? null, 0)],
    [t("direction.alpha"), fmt.percent(parameters.alpha ?? null, 0)],
    [t("jobs.period"), period],
  ];
}

function laboratoryRows(job: LaboratoryJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const parameters = job.parameters;
  const period = periodOf(parameters, t, fmt);
  return [
    [t("backtest.symbol"), parameters.symbol],
    [t("laboratory.preset"), t(`laboratory.preset.${parameters.preset ?? "balanced"}` as MessageKey)],
    [t("laboratory.direction"), t(`laboratory.direction.${parameters.direction ?? "long"}` as MessageKey)],
    [t("laboratory.seed"), parameters.seed == null ? "—" : String(parameters.seed)],
    [t("backtest.profile"), parameters.profile ?? t("backtest.profile.default")],
    [t("jobs.period"), period],
  ];
}

function incubationRows(job: IncubationJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const incubation = job.parameters.incubation;
  const strategy = incubation.name ? t(`backtest.strategy.${incubation.name}` as MessageKey) : incubation.definition_hash;
  return [
    [t("backtest.symbol"), incubation.symbol],
    [t("backtest.strategy"), strategy],
    [t("backtest.profile"), incubation.profile ?? t("backtest.profile.default")],
    [t("incubation.fixedAt"), fmt.dateTime(incubation.fixed_at)],
  ];
}

function portfolioIncubationRows(job: PortfolioIncubationJob, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  const { portfolio } = job.parameters;
  const name = (classic: string) => t(`backtest.strategy.${classic}` as MessageKey);
  return [
    ...portfolio.members.map((member, index): [string, string] => [
      fill(t("portfolioIncubation.memberN"), { n: fmt.number(index + 1, 0) }),
      `${incubatedLabel(member, name)} · ${fmt.percent(member.weight, 1)}`,
    ]),
    [t("backtest.capital"), fmt.number(portfolio.initial_capital, 0)],
    [t("incubation.fixedAt"), fmt.dateTime(portfolio.fixed_at)],
  ];
}

function rowsOf(job: JobDetail, t: (key: MessageKey) => string, fmt: ReturnType<typeof useI18n>["fmt"]): [string, string][] {
  if (job.kind === "backtest") return backtestRows(job, t, fmt);
  if (job.kind === "robustness") return robustnessRows(job, t, fmt);
  if (job.kind === "retests") return retestsRows(job, t, fmt);
  if (job.kind === "parameter_space") return parameterSpaceRows(job, t, fmt);
  if (job.kind === "conviction") return convictionRows(job, t, fmt);
  if (job.kind === "direction") return directionRows(job, t, fmt);
  if (job.kind === "laboratory") return laboratoryRows(job, t, fmt);
  if (job.kind === "incubation") return incubationRows(job, t, fmt);
  if (job.kind === "portfolio_incubation") return portfolioIncubationRows(job, t, fmt);
  return simulationRows(job, t, fmt);
}

function Parameters({ job }: { job: JobDetail }) {
  const { t, fmt } = useI18n();
  const rows = rowsOf(job, t, fmt);
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-2">
      {rows.map(([label, value]) => (
        <div key={label} className="min-w-0">
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="break-words tabular text-text">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** What a job produced, in the view of its kind. */
function JobResult({ job }: { job: JobDetail }) {
  if (job.kind === "backtest") return job.result ? <BacktestResult data={job.result} /> : null;
  if (job.kind === "robustness") return job.result ? <RobustnessResult data={job.result} /> : null;
  if (job.kind === "retests") return job.result ? <RetestsResult data={job.result} /> : null;
  if (job.kind === "parameter_space") return job.result ? <ParameterSpaceResult data={job.result} symbol={job.parameters.symbol} /> : null;
  if (job.kind === "conviction") return job.result ? <ConvictionResult data={job.result} symbol={job.parameters.symbol} /> : null;
  if (job.kind === "direction") return job.result ? <DirectionResult data={job.result} /> : null;
  if (job.kind === "laboratory") return job.result ? <LaboratoryResult data={job.result} /> : null;
  if (job.kind === "incubation") return job.result ? <IncubationResult data={job.result} /> : null;
  if (job.kind === "portfolio_incubation") return job.result ? <PortfolioIncubationResult data={job.result} /> : null;
  return job.result ? <SimulationResult data={job.result} currency={job.parameters.portfolio.base_currency ?? "EUR"} /> : null;
}

/** Why a job failed and what to do about it, in the reader's language; the API's words below. */
function JobFailure({ job, error }: { job: JobDetail; error: NonNullable<JobDetail["error"]> }) {
  const { t } = useI18n();
  const resubmit = useResubmitJob();
  const kind = jobErrorKind(error.type);
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-md border border-[color-mix(in_srgb,var(--critical)_35%,transparent)] p-3 text-[13px]">
      <p className="font-medium text-critical-text">{t(`jobs.error.${kind}.title` as MessageKey)}</p>
      <div>
        <p className="text-xs font-medium text-muted">{t("jobs.whatToDo")}</p>
        <p className="mt-0.5 leading-relaxed text-text-2">{t(`jobs.error.${kind}.action` as MessageKey)}</p>
      </div>
      <details className="text-xs text-muted">
        <summary className="cursor-pointer select-none">{t("jobs.technicalDetail")}</summary>
        <p className="mt-1 break-words">
          {error.title}: {error.detail}
        </p>
      </details>
      {retryHelps(error.type) ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => resubmit.mutate(job)} disabled={resubmit.isPending || resubmit.isSuccess}>
            <RotateCw aria-hidden className="size-3.5" />
            {t("jobs.retry")}
          </Button>
          {resubmit.isSuccess ? <p role="status" className="text-xs text-text-2">{t("jobs.retried")}</p> : null}
        </div>
      ) : null}
      {resubmit.error ? <ProblemAlert error={resubmit.error} /> : null}
    </div>
  );
}

function JobDetail({ id, onRemoved }: { id: string; onRemoved: () => void }) {
  const { t, fmt } = useI18n();
  const job = useJob(id);
  const health = useHealth();
  const workers = health.data?.workers;
  const cancel = useCancelJob();
  const remove = useDeleteJob();
  const [confirming, setConfirming] = useState(false);
  const data = job.data;

  if (job.isLoading) return <Skeleton className="h-[320px]" />;
  if (job.isError && problemKind(job.error) === "not-found") {
    return (
      <Card title={t("jobs.detail")}>
        <p className="text-[13px] text-text-2">{t("jobs.gone")}</p>
      </Card>
    );
  }
  if (job.isError || !data) return <ProblemAlert error={job.error} onRetry={() => void job.refetch()} />;

  const seconds = runSeconds(data);
  const failure = cancel.error ?? remove.error;
  return (
    <div className="flex min-w-0 flex-col gap-6">
      <Card
        title={t(`jobs.kind.${data.kind}` as MessageKey)}
        subtitle={fill(t("jobs.submitted"), { when: fmt.dateTime(data.created_at) })}
        actions={<Badge tone={statusTone(data.status)}>{t(isPaused(data) ? "jobs.status.paused" : STATUS[data.status])}</Badge>}
      >
        <div className="flex flex-col gap-4">
          {!isFinished(data.status) ? <ProgressBar job={data} /> : null}
          {data.cancel_requested && !isFinished(data.status) ? <p className="text-[13px] text-text-2">{t("jobs.cancelling")}</p> : null}
          {waitingForWorker(data, workers) ? (
            <p role="status" className="flex items-start gap-2 text-[13px] leading-relaxed text-text-2">
              <Hourglass aria-hidden className="mt-0.5 size-4 shrink-0" />
              {t(workers === 0 ? "jobs.noWorkerRunning" : "jobs.noWorker")}
            </p>
          ) : null}
          {isPaused(data) ? (
            <p role="status" className="flex items-start gap-2 text-[13px] leading-relaxed text-text-2">
              <PauseCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
              {t("jobs.paused")}
            </p>
          ) : null}
          {data.status === "failed" && data.error ? <JobFailure job={data} error={data.error} /> : null}
          <Parameters job={data} />
          <p className="text-xs text-muted tabular">
            {data.started_at ? fill(t("jobs.started"), { when: fmt.dateTime(data.started_at) }) : t("jobs.notStarted")}
            {seconds !== null ? ` · ${fill(t(`jobs.${attemptLabel(data)}`), { seconds: fmt.number(seconds, 1) })}` : null}
            {data.attempts > 1 ? ` · ${fill(t("jobs.attempts"), { count: data.attempts, lost: data.attempts - 1 })}` : null}
          </p>
          <div className="flex flex-wrap gap-2">
            {canCancel(data) ? (
              <Button size="sm" onClick={() => cancel.mutate(data.id)} disabled={cancel.isPending}>
                <Ban aria-hidden className="size-3.5" />
                {t("jobs.cancel")}
              </Button>
            ) : null}
            {canDelete(data) ? (
              confirming ? (
                <Button size="sm" variant="ghost" className="text-critical-text" onClick={() => remove.mutate(data.id, { onSuccess: onRemoved })} disabled={remove.isPending}>
                  {t("jobs.confirmDelete")}
                </Button>
              ) : (
                <Button size="sm" onClick={() => setConfirming(true)}>
                  <Trash2 aria-hidden className="size-3.5" />
                  {t("jobs.delete")}
                </Button>
              )
            ) : null}
          </div>
          {failure ? <ProblemAlert error={failure} /> : null}
        </div>
      </Card>
      {data.status === "succeeded" && data.result ? <JobResult job={data} /> : null}
    </div>
  );
}

function JobsContent() {
  const { t } = useI18n();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const jobs = useJobs();
  const selected = params.get("id");
  const select = (id: string | null) => router.replace(id === null ? pathname : `${pathname}?id=${id}`);

  if (jobs.isError && problemKind(jobs.error) === "persistence-not-configured") {
    return (
      <>
        <PageHeader title={t("jobs.title")} subtitle={t("jobs.subtitle")} />
        <Card title={t("jobs.list")}>
          <p className="text-[13px] leading-relaxed text-text-2">{t("jobs.off")}</p>
        </Card>
      </>
    );
  }
  return (
    <>
      <PageHeader title={t("jobs.title")} subtitle={t("jobs.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[340px_minmax(0,1fr)]">
        <JobList selected={selected} onSelect={select} />
        {selected ? (
          <JobDetail key={selected} id={selected} onRemoved={() => select(null)} />
        ) : (
          <Card title={t("jobs.detail")}>
            <p className="text-[13px] text-text-2">{t("jobs.pick")}</p>
          </Card>
        )}
      </div>
    </>
  );
}

export default function JobsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[400px]" />}>
      <JobsContent />
    </Suspense>
  );
}
