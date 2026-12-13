"use client";

import { useState, type FormEvent } from "react";

import { CopyResult } from "@/components/analysis/copying";
import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Refreshing, Select, Skeleton, Textarea } from "@/components/ui";
import { useCopy } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { copyRequest, DELAYS, EXAMPLE_TRADES, parseTrades, type CopyRequest } from "@/lib/util/copying";

interface Form {
  symbol: string;
  leader: string;
  source: string;
  trades: string;
  delays: number;
  start: string;
  end: string;
}

const DEFAULTS: Form = { symbol: "SAN.MC", leader: "", source: "manual", trades: "", delays: 5, start: "", end: "" };

export default function CopyPage() {
  const { t, fmt } = useI18n();
  const [form, setForm] = useState<Form>(DEFAULTS);
  const [request, setRequest] = useState<CopyRequest | null>(null);
  const [tried, setTried] = useState(false);
  const copy = useCopy(request);
  const data = copy.data;
  const { trades, problems } = parseTrades(form.trades);

  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    const next = copyRequest(form);
    if (next !== null) setRequest(next);
  };
  const example = () => setForm((current) => ({ ...current, leader: current.leader || "synthetic-leader", source: "synthetic", trades: EXAMPLE_TRADES }));

  return (
    <>
      <PageHeader title={t("copy.title")} subtitle={t("copy.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[340px_minmax(0,1fr)]">
        <Card title={t("copy.parameters")} subtitle={t("copy.note")}>
          <form className="flex flex-col gap-4" onSubmit={submit}>
            <Field label={t("copy.symbol")} htmlFor="cp-symbol">
              <Input id="cp-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Field label={t("copy.leader")} hint={t("copy.leaderHint")} htmlFor="cp-leader">
                <Input id="cp-leader" value={form.leader} onChange={(e) => set("leader", e.target.value)} className="font-mono" autoComplete="off" />
              </Field>
              <Field label={t("copy.source")} htmlFor="cp-source">
                <Input id="cp-source" value={form.source} onChange={(e) => set("source", e.target.value)} autoComplete="off" />
              </Field>
            </div>
            <Field label={t("copy.trades")} hint={t("copy.tradesHint")} htmlFor="cp-trades">
              <Textarea id="cp-trades" value={form.trades} onChange={(e) => set("trades", e.target.value)} className="font-mono text-xs" spellCheck={false} placeholder={EXAMPLE_TRADES} />
            </Field>
            <Button type="button" onClick={example}>
              {t("copy.example")}
            </Button>
            {tried && (problems.length > 0 || trades.length === 0) ? (
              <ul role="alert" className="flex flex-col gap-1 text-[13px] leading-relaxed text-critical-text">
                {trades.length === 0 && problems.length === 0 ? <li>{t("copy.empty")}</li> : null}
                {problems.map((p) => (
                  <li key={p.line}>{fill(t("copy.unreadable"), { line: fmt.number(p.line, 0), problem: t(`copy.problem.${p.problem}` as MessageKey) })}</li>
                ))}
              </ul>
            ) : null}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Field label={t("copy.start")} htmlFor="cp-start">
                <Input id="cp-start" type="date" value={form.start} onChange={(e) => set("start", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("copy.end")} htmlFor="cp-end">
                <Input id="cp-end" type="date" value={form.end} onChange={(e) => set("end", e.target.value)} className="tabular" />
              </Field>
            </div>
            <Field label={t("copy.delays")} htmlFor="cp-delays">
              <Select id="cp-delays" value={form.delays} onChange={(e) => set("delays", Number(e.target.value))}>
                {DELAYS.map((delay) => (
                  <option key={delay} value={delay}>
                    {fill(t(delay === 1 ? "copy.bars.one" : "copy.bars.other"), { count: fmt.number(delay, 0) })}
                  </option>
                ))}
              </Select>
            </Field>
            <Button type="submit" variant="primary">
              {t("common.run")}
            </Button>
          </form>
        </Card>

        <div className="flex min-w-0 flex-col gap-6">
          {copy.isError ? <ProblemAlert error={copy.error} onRetry={() => void copy.refetch()} /> : null}
          {request === null ? null : !data ? (
            copy.isError ? null : (
              <>
                <Skeleton className="h-[110px]" />
                <Skeleton className="h-[320px]" />
              </>
            )
          ) : (
            <Refreshing active={copy.isFetching}>
              <CopyResult data={data} />
            </Refreshing>
          )}
        </div>
      </div>
    </>
  );
}
