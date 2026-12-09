"use client";

import { Hourglass, ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { BacktestResult } from "@/components/analysis/backtest";
import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Refreshing, Select, Skeleton, Textarea } from "@/components/ui";
import { problemKind, useBacktest, useCostProfiles, useSubmitBacktestJob, useSubmitRobustnessJob } from "@/lib/api/queries";
import type { MessageKey } from "@/lib/i18n/messages";
import {
  backtestRequest,
  CLASSICS,
  EXAMPLE,
  OWN,
  parseStrategy,
  strategyText,
  type BacktestRequest,
  type ClassicName,
  type StrategyChoice,
  type StrategyDefinition,
} from "@/lib/util/backtest";
import { PRESETS, type Preset } from "@/lib/util/robustness";

interface Form {
  symbol: string;
  strategy: StrategyChoice;
  definition: string;
  start: string;
  end: string;
  profile: string;
  commission: string;
  initialCapital: number;
  preset: Preset;
}

const DEFAULTS: Form = {
  symbol: "SAN.MC",
  strategy: "sma_crossover",
  definition: strategyText(EXAMPLE),
  start: "",
  end: "",
  profile: "",
  commission: "",
  initialCapital: 10_000,
  preset: "balanced",
};

/** The form a link opens: a strategy written as data (a Laboratory's candidate) and its symbol. */
function linkedForm(params: { get(name: string): string | null }): Form {
  const linked = params.get("strategy");
  const symbol = params.get("symbol") ?? DEFAULTS.symbol;
  if (linked === null) return { ...DEFAULTS, symbol };
  const strategy = parseStrategy(linked);
  return { ...DEFAULTS, symbol, strategy: OWN, definition: strategy ? strategyText(strategy) : linked };
}

/** The strategy the form chose: a classic's name, or the one written as data (`null`: it is not JSON). */
function chosen(form: Form): ClassicName | StrategyDefinition | null {
  return form.strategy === OWN ? parseStrategy(form.definition) : form.strategy;
}

function requestOf(form: Form): BacktestRequest | null {
  const strategy = chosen(form);
  return strategy === null ? null : backtestRequest({ ...form, strategy });
}

export default function BacktestPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[600px]" />}>
      <Backtest />
    </Suspense>
  );
}

function Backtest() {
  const { t } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const [form, setForm] = useState<Form>(() => linkedForm(params));
  const [request, setRequest] = useState<BacktestRequest | null>(() => requestOf(form));
  const [unreadable, setUnreadable] = useState(() => request === null);
  const backtest = useBacktest(request);
  const profiles = useCostProfiles();
  const background = useSubmitBacktestJob();
  const robustness = useSubmitRobustnessJob();
  const data = backtest.data;

  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((current) => ({ ...current, [key]: value }));
  // What the form asks for; a strategy written as data that is not JSON stops it here.
  const ask = (run: (request: BacktestRequest) => void) => {
    const next = requestOf(form);
    setUnreadable(next === null);
    if (next !== null) run(next);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    ask(setRequest);
  };
  // In the background: the job is queued and its page follows it until it finishes.
  const runInBackground = () => ask((next) => background.mutate(next, { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) }));
  // Every robustness control is hundreds of backtests: always a job (ADR-0055).
  const testRobustness = () =>
    ask((next) => robustness.mutate({ ...next, preset: form.preset }, { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) }));
  const failed = background.isError ? background.error : robustness.isError ? robustness.error : null;

  return (
    <>
      <PageHeader title={t("backtest.title")} subtitle={t("backtest.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <Card title={t("backtest.parameters")} subtitle={t("backtest.note")}>
          <form className="flex flex-col gap-4" onSubmit={submit}>
            <Field label={t("backtest.symbol")} htmlFor="bt-symbol">
              <Input id="bt-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
            </Field>
            <Field label={t("backtest.strategy")} htmlFor="bt-strategy">
              <Select id="bt-strategy" value={form.strategy} onChange={(e) => set("strategy", e.target.value as StrategyChoice)}>
                {CLASSICS.map((name) => (
                  <option key={name} value={name}>
                    {t(`backtest.strategy.${name}` as MessageKey)}
                  </option>
                ))}
                <option value={OWN}>{t("backtest.strategy.own")}</option>
              </Select>
            </Field>
            {form.strategy === OWN ? (
              <Field label={t("backtest.definition")} hint={t("backtest.definitionHint")} htmlFor="bt-definition">
                <Textarea
                  id="bt-definition"
                  value={form.definition}
                  onChange={(e) => set("definition", e.target.value)}
                  className="font-mono text-xs"
                  spellCheck={false}
                  aria-invalid={unreadable}
                />
              </Field>
            ) : null}
            {form.strategy === OWN && unreadable ? (
              <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
                {t("backtest.definitionUnreadable")}
              </p>
            ) : null}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Field label={t("backtest.start")} htmlFor="bt-start">
                <Input id="bt-start" type="date" value={form.start} onChange={(e) => set("start", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.end")} htmlFor="bt-end">
                <Input id="bt-end" type="date" value={form.end} onChange={(e) => set("end", e.target.value)} className="tabular" />
              </Field>
            </div>
            <Field label={t("backtest.profile")} htmlFor="bt-profile">
              <Select id="bt-profile" value={form.profile} onChange={(e) => set("profile", e.target.value)}>
                <option value="">{t("backtest.profile.default")}</option>
                {(profiles.data ?? []).map((profile) => (
                  <option key={profile.key} value={profile.key}>
                    {`${profile.key} · ${profile.name}`}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("backtest.commission")} hint={t("backtest.commissionHint")} htmlFor="bt-commission">
                <Input id="bt-commission" type="number" min={0} step="any" value={form.commission} onChange={(e) => set("commission", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.capital")} htmlFor="bt-capital">
                <Input id="bt-capital" type="number" min={1} step="any" value={form.initialCapital} onChange={(e) => set("initialCapital", Number(e.target.value))} className="tabular" />
              </Field>
            </div>
            <div className="flex flex-col gap-2">
              <Button type="submit" variant="primary">
                {t("common.run")}
              </Button>
              <Button type="button" onClick={runInBackground} disabled={background.isPending}>
                <Hourglass aria-hidden className="size-3.5" />
                {t("backtest.background")}
              </Button>
            </div>
            <Field label={t("backtest.preset")} htmlFor="bt-preset">
              <Select id="bt-preset" value={form.preset} onChange={(e) => set("preset", e.target.value as Preset)}>
                {PRESETS.map((preset) => (
                  <option key={preset} value={preset}>
                    {t(`robustness.preset.${preset}` as MessageKey)}
                  </option>
                ))}
              </Select>
            </Field>
            <Button type="button" onClick={testRobustness} disabled={robustness.isPending}>
              <ShieldCheck aria-hidden className="size-3.5" />
              {t("backtest.robustness")}
            </Button>
            {failed ? (
              problemKind(failed) === "persistence-not-configured" ? (
                <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
                  {t("jobs.off")}
                </p>
              ) : (
                <ProblemAlert error={failed} />
              )
            ) : null}
          </form>
        </Card>

        <div className="flex min-w-0 flex-col gap-6">
          {backtest.isError ? <ProblemAlert error={backtest.error} onRetry={() => void backtest.refetch()} /> : null}
          {!data ? (
            backtest.isError || request === null ? null : (
              <>
                <Skeleton className="h-[110px]" />
                <Skeleton className="h-[320px]" />
              </>
            )
          ) : (
            <Refreshing active={backtest.isFetching}>
              <BacktestResult data={data} />
            </Refreshing>
          )}
        </div>
      </div>
    </>
  );
}
