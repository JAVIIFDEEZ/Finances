"use client";

import { Hourglass } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { CallsTable, HitsByGroup, HitsOverTime, LiveScoring, Reliability, TrackRecordView } from "@/components/analysis/predictions";
import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Refreshing, Select, Skeleton } from "@/components/ui";
import { problemKind, usePredictions, useSubmitDirectionJob, useTrackRecord } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import {
  DIRECTION_DEFAULTS,
  directionRequest,
  formProblems,
  FREQUENCIES,
  HISTORY_LIMIT,
  MAX_ALPHA,
  MAX_HORIZON,
  symbolFilter,
  waiting,
  type DirectionForm,
  type DirectionFrequency,
} from "@/lib/util/predictions";

/**
 * The direction model's live calls (ADR-0069, ADR-0070): ask it for a call on the latest bar
 * of a symbol, as a background job whose call goes into the record, and follow what the
 * calls are worth once their bars close, with the drift that says whether it keeps its promise.
 */
export default function PredictionsPage() {
  const { t, fmt } = useI18n();
  const router = useRouter();
  const [form, setForm] = useState<DirectionForm>(DIRECTION_DEFAULTS);
  const [filter, setFilter] = useState("");
  const symbol = symbolFilter(filter);
  const record = useTrackRecord(symbol);
  const history = usePredictions(symbol, HISTORY_LIMIT);
  const submit = useSubmitDirectionJob();
  const problems = formProblems(form);

  const set = <K extends keyof DirectionForm>(key: K, value: DirectionForm[K]) => setForm((current) => ({ ...current, [key]: value }));
  const ask = (event: FormEvent) => {
    event.preventDefault();
    if (problems.length > 0) return;
    // Always a job: the model trains on years of bars; its page follows it to the end.
    submit.mutate(directionRequest(form), { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) });
  };
  const unconfigured = [record.error, history.error, submit.error].some((error) => problemKind(error) === "persistence-not-configured");
  const failed = !unconfigured ? (record.error ?? history.error) : null;
  const queue = history.data ? waiting(history.data.calls, new Date()) : null;

  return (
    <>
      <PageHeader title={t("predictions.title")} subtitle={t("predictions.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          <Card title={t("predictions.ask")} subtitle={t("predictions.askNote")}>
            <form className="flex flex-col gap-4" onSubmit={ask} noValidate>
              <Field label={t("backtest.symbol")} htmlFor="pr-symbol">
                <Input id="pr-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label={t("predictions.frequency")} htmlFor="pr-frequency">
                  <Select id="pr-frequency" value={form.frequency} onChange={(e) => set("frequency", e.target.value as DirectionFrequency)}>
                    {FREQUENCIES.map((frequency) => (
                      <option key={frequency} value={frequency}>
                        {t(`predictions.frequency.${frequency}` as MessageKey)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("direction.horizon")} htmlFor="pr-horizon">
                  <Input id="pr-horizon" type="number" min={1} max={MAX_HORIZON} step={1} value={form.horizon} onChange={(e) => set("horizon", Number(e.target.value))} className="tabular" />
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label={t("direction.alpha")} htmlFor="pr-alpha">
                  <Input id="pr-alpha" type="number" min={0.01} max={MAX_ALPHA} step={0.01} value={form.alpha} onChange={(e) => set("alpha", Number(e.target.value))} className="tabular" />
                </Field>
                <Field label={t("backtest.start")} htmlFor="pr-start">
                  <Input id="pr-start" type="date" value={form.start} onChange={(e) => set("start", e.target.value)} className="tabular" />
                </Field>
              </div>
              {problems.length > 0 ? (
                <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
                  {problems.map((problem) => t(`predictions.problem.${problem}` as MessageKey)).join(" ")}
                </p>
              ) : null}
              <Button type="submit" variant="primary" disabled={submit.isPending || problems.length > 0}>
                <Hourglass aria-hidden className="size-3.5" />
                {t("predictions.submit")}
              </Button>
              {submit.isError && problemKind(submit.error) !== "persistence-not-configured" ? <ProblemAlert error={submit.error} /> : null}
            </form>
          </Card>
          <Card title={t("predictions.filter")}>
            <Field label={t("predictions.filterSymbol")} hint={t("predictions.filterHint")} htmlFor="pr-filter">
              <Input id="pr-filter" value={filter} onChange={(e) => setFilter(e.target.value)} className="font-mono" autoComplete="off" placeholder={t("predictions.allSymbols")} />
            </Field>
          </Card>
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          {unconfigured ? (
            <p role="alert" className="rounded-lg border hairline bg-surface px-4 py-3 text-[13px] leading-relaxed text-text-2">
              {t("predictions.off")}
            </p>
          ) : null}
          {failed ? <ProblemAlert error={failed} onRetry={() => void Promise.all([record.refetch(), history.refetch()])} /> : null}
          {unconfigured || failed ? null : !record.data || !history.data ? (
            <>
              <Skeleton className="h-[160px]" />
              <Skeleton className="h-[320px]" />
            </>
          ) : (
            <Refreshing active={record.isFetching || history.isFetching}>
              <div className="flex flex-col gap-6">
                <TrackRecordView data={record.data} />
                {queue && queue.overdue > 0 ? (
                  <p role="status" className="text-[13px] leading-relaxed text-text-2">
                    {fill(t("predictions.overdue"), { overdue: fmt.number(queue.overdue, 0) })}
                  </p>
                ) : null}
                <LiveScoring data={record.data} />
                <Reliability data={record.data} />
                <HitsOverTime data={record.data} />
                <HitsByGroup data={record.data} />
                <CallsTable calls={history.data.calls} total={history.data.total} />
              </div>
            </Refreshing>
          )}
        </div>
      </div>
    </>
  );
}
