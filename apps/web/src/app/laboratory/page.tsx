"use client";

import { Dna } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useI18n } from "@/components/providers";
import { Button, Card, Field, Input, PageHeader, ProblemAlert, Select, Skeleton } from "@/components/ui";
import { problemKind, useCostProfiles, useLaboratorySearches, useSubmitLaboratoryJob } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { DIRECTIONS, familyOf, LABORATORY_DEFAULTS, laboratoryProblems, laboratoryRequest, MAX_SEED, PRESETS, type Direction, type LaboratoryForm, type Preset, type Search, type SearchFamily } from "@/lib/util/laboratory";
import { noteHref } from "@/lib/util/methodology";

const TRIALS_NOTE = noteHref("laboratory_trials");

function NoteHeader({ label }: { label: string }) {
  return (
    <Link href={TRIALS_NOTE} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {label}
    </Link>
  );
}

/** What the next search of the market typed will be deflated by, before it is queued. */
function FamilyHint({ families, symbol }: { families: readonly SearchFamily[]; symbol: string }) {
  const { t, fmt } = useI18n();
  if (!symbol.trim()) return null;
  const family = familyOf(families, symbol);
  return (
    <p role="status" className="text-xs leading-relaxed text-text-2">
      {family
        ? fill(t("laboratory.family.prior"), { symbol: family.symbol, searches: fmt.number(family.searches, 0), tried: fmt.number(family.tried, 0) })
        : t("laboratory.family.none")}
    </p>
  );
}

/** Queue a search: the generator explores, the gate tests the best, the holdout judges them. */
function SearchForm({ families }: { families: readonly SearchFamily[] }) {
  const { t } = useI18n();
  const router = useRouter();
  const [form, setForm] = useState<LaboratoryForm>(LABORATORY_DEFAULTS);
  const profiles = useCostProfiles();
  const submit = useSubmitLaboratoryJob();
  const problems = laboratoryProblems(form);

  const set = <K extends keyof LaboratoryForm>(key: K, value: LaboratoryForm[K]) => setForm((current) => ({ ...current, [key]: value }));
  const send = (event: FormEvent) => {
    event.preventDefault();
    if (problems.length > 0) return;
    // Always a job: thousands of backtests; its page follows it and shows the result.
    submit.mutate(laboratoryRequest(form), { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) });
  };

  return (
    <Card title={t("laboratory.search")} subtitle={t("laboratory.searchNote")}>
      <form className="flex flex-col gap-4" onSubmit={send} noValidate>
        <Field label={t("backtest.symbol")} htmlFor="lab-symbol">
          <Input id="lab-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
        </Field>
        <FamilyHint families={families} symbol={form.symbol} />
        <Field label={t("laboratory.preset")} htmlFor="lab-preset">
          <Select id="lab-preset" value={form.preset} onChange={(e) => set("preset", e.target.value as Preset)}>
            {PRESETS.map((preset) => (
              <option key={preset} value={preset}>
                {t(`laboratory.preset.${preset}` as MessageKey)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("laboratory.direction")} htmlFor="lab-direction">
          <Select id="lab-direction" value={form.direction} onChange={(e) => set("direction", e.target.value as Direction)}>
            {DIRECTIONS.map((direction) => (
              <option key={direction} value={direction}>
                {t(`laboratory.direction.${direction}` as MessageKey)}
              </option>
            ))}
          </Select>
        </Field>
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
        <div className="grid grid-cols-2 items-start gap-3">
          <Field label={t("backtest.commission")} hint={t("backtest.commissionHint")} htmlFor="lab-commission">
            <Input id="lab-commission" type="number" min={0} step="any" value={form.commission} onChange={(e) => set("commission", e.target.value)} className="tabular" />
          </Field>
          <Field label={t("backtest.capital")} htmlFor="lab-capital">
            <Input id="lab-capital" type="number" min={1} step="any" value={form.initialCapital} onChange={(e) => set("initialCapital", Number(e.target.value))} className="tabular" />
          </Field>
        </div>
        <Field label={t("laboratory.seed")} hint={t("laboratory.seedHint")} htmlFor="lab-seed">
          <Input id="lab-seed" type="number" min={0} max={MAX_SEED} step={1} value={form.seed} onChange={(e) => set("seed", e.target.value)} className="tabular" />
        </Field>
        {problems.length > 0 ? (
          <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
            {problems.map((problem) => t(`laboratory.problem.${problem}` as MessageKey)).join(" ")}
          </p>
        ) : null}
        <Button type="submit" variant="primary" disabled={submit.isPending || problems.length > 0}>
          <Dna aria-hidden className="size-3.5" />
          {t("laboratory.submit")}
        </Button>
        {submit.isError ? (
          problemKind(submit.error) === "persistence-not-configured" ? (
            <p role="alert" className="text-[13px] leading-relaxed text-text-2">
              {t("laboratory.off")}
            </p>
          ) : (
            <ProblemAlert error={submit.error} />
          )
        ) : null}
      </form>
    </Card>
  );
}

function FamiliesTable({ families }: { families: readonly SearchFamily[] }) {
  const { t, fmt } = useI18n();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] text-[13px]">
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b hairline">
            <th className="px-4 py-2.5 font-medium">{t("laboratory.col.market")}</th>
            <th className="px-4 py-2.5 text-right font-medium">
              <NoteHeader label={t("laboratory.col.searches")} />
            </th>
            <th className="px-4 py-2.5 text-right font-medium">
              <NoteHeader label={t("laboratory.col.familyTried")} />
            </th>
            <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.last")}</th>
          </tr>
        </thead>
        <tbody>
          {families.map((family) => (
            <tr key={`${family.symbol}-${family.frequency}`} className="border-b hairline last:border-0">
              <td className="whitespace-nowrap px-4 py-2.5">
                <span className="font-mono font-medium text-text">{family.symbol}</span>
                <span className="text-muted">{` · ${family.frequency}`}</span>
              </td>
              <td className="px-4 py-2.5 text-right tabular">{fmt.number(family.searches, 0)}</td>
              <td className="px-4 py-2.5 text-right tabular">{fmt.number(family.tried, 0)}</td>
              <td className="whitespace-nowrap px-4 py-2.5 text-right text-text-2 tabular">{fmt.dateTime(family.last)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SearchesTable({ searches }: { searches: readonly Search[] }) {
  const { t, fmt } = useI18n();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-[13px]">
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b hairline">
            <th className="px-4 py-2.5 font-medium">{t("laboratory.col.when")}</th>
            <th className="px-4 py-2.5 font-medium">{t("laboratory.col.market")}</th>
            <th className="px-4 py-2.5 font-medium">{t("laboratory.preset")}</th>
            <th className="px-4 py-2.5 font-medium">{t("laboratory.direction")}</th>
            <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.seed")}</th>
            <th className="px-4 py-2.5 text-right font-medium">
              <NoteHeader label={t("laboratory.col.tried")} />
            </th>
            <th className="px-4 py-2.5 text-right font-medium">
              <NoteHeader label={t("laboratory.col.prior")} />
            </th>
            <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.finalists")}</th>
          </tr>
        </thead>
        <tbody>
          {searches.map((search) => (
            <tr key={search.id} className="border-b hairline last:border-0">
              <td className="whitespace-nowrap px-4 py-2.5 text-text-2 tabular">{fmt.dateTime(search.recorded_at)}</td>
              <td className="whitespace-nowrap px-4 py-2.5">
                <span className="font-mono font-medium text-text">{search.symbol}</span>
                <span className="text-muted">{` · ${search.frequency}`}</span>
              </td>
              <td className="px-4 py-2.5">{PRESETS.includes(search.preset as Preset) ? t(`laboratory.preset.short.${search.preset}` as MessageKey) : search.preset}</td>
              <td className="px-4 py-2.5">{t(`laboratory.direction.${search.direction}` as MessageKey)}</td>
              <td className="px-4 py-2.5 text-right font-mono text-text-2">{search.seed}</td>
              <td className="px-4 py-2.5 text-right tabular">{fmt.number(search.tried, 0)}</td>
              <td className="px-4 py-2.5 text-right tabular">{fmt.number(search.prior_tried, 0)}</td>
              <td className="px-4 py-2.5 text-right tabular">{fmt.number(search.finalists.length, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The Laboratory (ADR-0060, ADR-0076): search a market for strategies and gate the best, and
 * see every market searched with the trials its next search will be deflated by.
 */
export default function LaboratoryPage() {
  const { t } = useI18n();
  const registry = useLaboratorySearches();
  const unconfigured = problemKind(registry.error) === "persistence-not-configured";
  const families = registry.data?.families ?? [];
  const searches = registry.data?.searches ?? [];

  return (
    <>
      <PageHeader title={t("laboratory.title")} subtitle={t("laboratory.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <SearchForm families={families} />
        <div className="flex min-w-0 flex-col gap-6">
          <Card title={t("laboratory.families")} subtitle={t("laboratory.familiesNote")} padded={unconfigured || registry.isLoading || registry.isError || families.length === 0}>
            {unconfigured ? (
              <p role="alert" className="text-[13px] leading-relaxed text-text-2">
                {t("laboratory.off")}
              </p>
            ) : registry.isLoading ? (
              <Skeleton className="h-24" />
            ) : registry.isError ? (
              <ProblemAlert error={registry.error} onRetry={() => void registry.refetch()} />
            ) : families.length === 0 ? (
              <p className="text-[13px] leading-relaxed text-text-2">{t("laboratory.empty")}</p>
            ) : (
              <FamiliesTable families={families} />
            )}
          </Card>
          {searches.length > 0 ? (
            <Card title={t("laboratory.searches")} padded={false}>
              <SearchesTable searches={searches} />
            </Card>
          ) : null}
        </div>
      </div>
    </>
  );
}
