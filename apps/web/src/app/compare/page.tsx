"use client";

import { useState, type FormEvent } from "react";

import { ComparisonResult } from "@/components/analysis/comparison";
import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Refreshing, Select, Skeleton } from "@/components/ui";
import { useCostProfiles, useStrategyComparison } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { CLASSICS, type ClassicName } from "@/lib/util/backtest";
import { compareRequest, LETTERS, type CompareRequest } from "@/lib/util/comparison";

interface Form {
  symbol: string;
  strategies: (ClassicName | "")[];
  start: string;
  end: string;
  profile: string;
  commission: string;
  initialCapital: number;
}

const DEFAULTS: Form = {
  symbol: "SAN.MC",
  strategies: ["sma_crossover", "ema_trend", "macd_crossover", ""],
  start: "",
  end: "",
  profile: "",
  commission: "",
  initialCapital: 10_000,
};

export default function ComparePage() {
  const { t } = useI18n();
  const [form, setForm] = useState<Form>(DEFAULTS);
  const [request, setRequest] = useState<CompareRequest | null>(() => compareRequest(DEFAULTS));
  const [tried, setTried] = useState(false);
  const comparison = useStrategyComparison(request);
  const profiles = useCostProfiles();
  const data = comparison.data;
  const ready = compareRequest(form) !== null;

  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((current) => ({ ...current, [key]: value }));
  const choose = (slot: number, name: ClassicName | "") => set("strategies", form.strategies.map((current, index) => (index === slot ? name : current)));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    const next = compareRequest(form);
    if (next !== null) setRequest(next);
  };

  return (
    <>
      <PageHeader title={t("compare.title")} subtitle={t("compare.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <Card title={t("compare.parameters")} subtitle={t("compare.note")}>
          <form className="flex flex-col gap-4" onSubmit={submit}>
            <Field label={t("backtest.symbol")} htmlFor="cmp-symbol">
              <Input id="cmp-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              {form.strategies.map((name, slot) => (
                <Field key={LETTERS[slot]} label={fill(t("compare.strategy"), { letter: LETTERS[slot] ?? "" })} htmlFor={`cmp-strategy-${slot}`}>
                  <Select id={`cmp-strategy-${slot}`} value={name} onChange={(e) => choose(slot, e.target.value as ClassicName | "")}>
                    {slot >= 2 ? <option value="">{t("compare.none")}</option> : null}
                    {CLASSICS.map((classic) => (
                      <option key={classic} value={classic}>
                        {t(`backtest.strategy.${classic}` as MessageKey)}
                      </option>
                    ))}
                  </Select>
                </Field>
              ))}
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Field label={t("backtest.start")} htmlFor="cmp-start">
                <Input id="cmp-start" type="date" value={form.start} onChange={(e) => set("start", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.end")} htmlFor="cmp-end">
                <Input id="cmp-end" type="date" value={form.end} onChange={(e) => set("end", e.target.value)} className="tabular" />
              </Field>
            </div>
            <Field label={t("backtest.profile")} htmlFor="cmp-profile">
              <Select id="cmp-profile" value={form.profile} onChange={(e) => set("profile", e.target.value)}>
                <option value="">{t("backtest.profile.default")}</option>
                {(profiles.data ?? []).map((profile) => (
                  <option key={profile.key} value={profile.key}>
                    {`${profile.key} · ${profile.name}`}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("backtest.commission")} hint={t("backtest.commissionHint")} htmlFor="cmp-commission">
                <Input id="cmp-commission" type="number" min={0} step="any" value={form.commission} onChange={(e) => set("commission", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.capital")} htmlFor="cmp-capital">
                <Input id="cmp-capital" type="number" min={1} step="any" value={form.initialCapital} onChange={(e) => set("initialCapital", Number(e.target.value))} className="tabular" />
              </Field>
            </div>
            {tried && !ready ? (
              <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
                {t("compare.needTwo")}
              </p>
            ) : null}
            <Button type="submit" variant="primary">
              {t("common.run")}
            </Button>
          </form>
        </Card>

        <div className="flex min-w-0 flex-col gap-6">
          {comparison.isError ? <ProblemAlert error={comparison.error} onRetry={() => void comparison.refetch()} /> : null}
          {!data ? (
            comparison.isError ? null : (
              <>
                <Skeleton className="h-[110px]" />
                <Skeleton className="h-[320px]" />
              </>
            )
          ) : (
            <Refreshing active={comparison.isFetching}>
              <ComparisonResult data={data} />
            </Refreshing>
          )}
        </div>
      </div>
    </>
  );
}
