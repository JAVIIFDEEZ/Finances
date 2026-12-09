"use client";

import { Microscope } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Select } from "@/components/ui";
import { problemKind, useCostProfiles, useSubmitLaboratoryJob } from "@/lib/api/queries";
import type { MessageKey } from "@/lib/i18n/messages";
import { DIRECTIONS, laboratoryRequest, type Direction } from "@/lib/util/laboratory";
import { noteHref } from "@/lib/util/methodology";
import { PRESETS, type Preset } from "@/lib/util/robustness";

interface Form {
  symbol: string;
  start: string;
  end: string;
  profile: string;
  commission: string;
  initialCapital: number;
  preset: Preset;
  direction: Direction | "";
  seed: string;
}

const DEFAULTS: Form = { symbol: "SAN.MC", start: "", end: "", profile: "", commission: "", initialCapital: 10_000, preset: "balanced", direction: "", seed: "" };

/** The steps the Laboratory takes, each with the note that explains it (ADR-0057). */
const STEPS = [
  ["laboratory.how.search", "laboratory_fitness"],
  ["laboratory.how.gate", "laboratory"],
  ["laboratory.how.holdout", "holdout_confirmation"],
] as const satisfies readonly (readonly [MessageKey, string])[];

/**
 * The Laboratory (ADR-0060, ADR-0061): a market, a budget and a side, searched in the
 * background. The job's page follows it to what it found; this one says how it decides.
 */
export default function LaboratoryPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [form, setForm] = useState<Form>(DEFAULTS);
  const profiles = useCostProfiles();
  const search = useSubmitLaboratoryJob();

  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    search.mutate(laboratoryRequest(form), { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) });
  };

  return (
    <>
      <PageHeader title={t("laboratory.title")} subtitle={t("laboratory.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <Card title={t("laboratory.parameters")} subtitle={t("laboratory.note")}>
          <form className="flex flex-col gap-4" onSubmit={submit}>
            <Field label={t("backtest.symbol")} htmlFor="lab-symbol">
              <Input id="lab-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Field label={t("backtest.start")} htmlFor="lab-start">
                <Input id="lab-start" type="date" value={form.start} onChange={(e) => set("start", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.end")} htmlFor="lab-end">
                <Input id="lab-end" type="date" value={form.end} onChange={(e) => set("end", e.target.value)} className="tabular" />
              </Field>
            </div>
            <Field label={t("backtest.profile")} htmlFor="lab-profile">
              <Select id="lab-profile" value={form.profile} onChange={(e) => set("profile", e.target.value)}>
                <option value="">{t("backtest.profile.default")}</option>
                {(profiles.data ?? []).map((profile) => (
                  <option key={profile.key} value={profile.key}>
                    {`${profile.key} · ${profile.name}`}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("backtest.commission")} hint={t("backtest.commissionHint")} htmlFor="lab-commission">
                <Input id="lab-commission" type="number" min={0} step="any" value={form.commission} onChange={(e) => set("commission", e.target.value)} className="tabular" />
              </Field>
              <Field label={t("backtest.capital")} htmlFor="lab-capital">
                <Input id="lab-capital" type="number" min={1} step="any" value={form.initialCapital} onChange={(e) => set("initialCapital", Number(e.target.value))} className="tabular" />
              </Field>
            </div>
            <Field label={t("laboratory.preset")} htmlFor="lab-preset">
              <Select id="lab-preset" value={form.preset} onChange={(e) => set("preset", e.target.value as Preset)}>
                {PRESETS.map((preset) => (
                  <option key={preset} value={preset}>
                    {t(`laboratory.preset.${preset}` as MessageKey)}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("laboratory.direction")} htmlFor="lab-direction">
                <Select id="lab-direction" value={form.direction} onChange={(e) => set("direction", e.target.value as Direction | "")}>
                  <option value="">{t("laboratory.direction.default")}</option>
                  {DIRECTIONS.map((direction) => (
                    <option key={direction} value={direction}>
                      {t(`laboratory.direction.${direction}` as MessageKey)}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={t("laboratory.seed")} hint={t("laboratory.seedHint")} htmlFor="lab-seed">
                <Input id="lab-seed" type="number" min={0} step={1} value={form.seed} onChange={(e) => set("seed", e.target.value)} className="tabular" />
              </Field>
            </div>
            <Button type="submit" variant="primary" disabled={search.isPending}>
              <Microscope aria-hidden className="size-3.5" />
              {t("laboratory.submit")}
            </Button>
            {search.isError ? (
              problemKind(search.error) === "persistence-not-configured" ? (
                <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
                  {t("jobs.off")}
                </p>
              ) : (
                <ProblemAlert error={search.error} />
              )
            ) : null}
          </form>
        </Card>

        <Card title={t("laboratory.how")}>
          <ol className="flex list-decimal flex-col gap-3 pl-5 text-[13px] leading-relaxed text-text">
            {STEPS.map(([text, note]) => (
              <li key={text}>
                {t(text)}{" "}
                <Link href={noteHref(note)} className="text-accent hover:underline">
                  {t("methodology.link")}
                </Link>
              </li>
            ))}
          </ol>
          <p role="note" className="mt-4 rounded-md bg-surface-2 px-3 py-2 text-xs leading-relaxed text-text-2">
            {t("laboratory.how.luck")}
          </p>
        </Card>
      </div>
    </>
  );
}
