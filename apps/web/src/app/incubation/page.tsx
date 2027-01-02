"use client";

import { Gavel, Sprout } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { useI18n } from "@/components/providers";
import { Button, Card, cn, Field, Input, PageHeader, ProblemAlert, Select, Skeleton } from "@/components/ui";
import { problemKind, useCostProfiles, useFixIncubation, useIncubations, usePortfolioIncubations, useSubmitIncubationJob, useSubmitPortfolioIncubationJob } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { CLASSICS, type ClassicName } from "@/lib/util/backtest";
import { portfolioHref } from "@/lib/util/champions";
import { FLOOR, formProblems, INCUBATION_DEFAULTS, incubationRequest, MAX_MIN_DAYS, MAX_MIN_TRADES, type Incubation, type IncubationForm, type IncubationPolicy } from "@/lib/util/incubation";
import { incubatedStrategy, type PortfolioIncubation } from "@/lib/util/portfolioIncubation";

/** Fix a strategy: the server stamps the moment, and its forward record starts then. */
function FixForm({ onFixed }: { onFixed: (id: string) => void }) {
  const { t, fmt } = useI18n();
  const [form, setForm] = useState<IncubationForm>(INCUBATION_DEFAULTS);
  const profiles = useCostProfiles();
  const fix = useFixIncubation();
  const problems = formProblems(form);

  const set = <K extends keyof IncubationForm>(key: K, value: IncubationForm[K]) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (problems.length > 0) return;
    fix.mutate(incubationRequest(form), { onSuccess: ({ incubation }) => onFixed(incubation.id) });
  };
  const fixed = fix.data;

  return (
    <Card title={t("incubation.fix")} subtitle={t("incubation.fixNote")}>
      <form className="flex flex-col gap-4" onSubmit={submit} noValidate>
        <Field label={t("backtest.symbol")} htmlFor="in-symbol">
          <Input id="in-symbol" value={form.symbol} onChange={(e) => set("symbol", e.target.value)} className="font-mono" autoComplete="off" />
        </Field>
        <Field label={t("backtest.strategy")} htmlFor="in-strategy">
          <Select id="in-strategy" value={form.strategy} onChange={(e) => set("strategy", e.target.value as ClassicName)}>
            {CLASSICS.map((name) => (
              <option key={name} value={name}>
                {t(`backtest.strategy.${name}` as MessageKey)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("backtest.profile")} htmlFor="in-profile">
          <Select id="in-profile" value={form.profile} onChange={(e) => set("profile", e.target.value)}>
            <option value="">{t("backtest.profile.default")}</option>
            {(profiles.data ?? []).map((profile) => (
              <option key={profile.key} value={profile.key}>
                {`${profile.key} · ${profile.name}`}
              </option>
            ))}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("backtest.commission")} hint={t("backtest.commissionHint")} htmlFor="in-commission">
            <Input id="in-commission" type="number" min={0} step="any" value={form.commission} onChange={(e) => set("commission", e.target.value)} className="tabular" />
          </Field>
          <Field label={t("backtest.capital")} htmlFor="in-capital">
            <Input id="in-capital" type="number" min={1} step="any" value={form.initialCapital} onChange={(e) => set("initialCapital", Number(e.target.value))} className="tabular" />
          </Field>
        </div>
        <fieldset className="flex flex-col gap-3 border-t hairline pt-4">
          <legend className="sr-only">{t("incubation.policy")}</legend>
          <p aria-hidden className="text-xs font-medium text-text-2">
            {t("incubation.policy")}
          </p>
          <p className="text-xs leading-relaxed text-muted">
            {fill(t("incubation.policyNote"), { days: fmt.number(FLOOR.minDays, 0), trades: fmt.number(FLOOR.minTrades, 0), psr: fmt.number(FLOOR.minPsr, 2) })}
          </p>
          <div className="grid grid-cols-2 items-end gap-3">
            <Field label={t("incubation.minDays")} htmlFor="in-days">
              <Input id="in-days" type="number" min={FLOOR.minDays} max={MAX_MIN_DAYS} step="any" value={form.minDays} onChange={(e) => set("minDays", Number(e.target.value))} className="tabular" />
            </Field>
            <Field label={t("incubation.minTrades")} htmlFor="in-trades">
              <Input id="in-trades" type="number" min={FLOOR.minTrades} max={MAX_MIN_TRADES} step={1} value={form.minTrades} onChange={(e) => set("minTrades", Number(e.target.value))} className="tabular" />
            </Field>
          </div>
          <Field label={t("incubation.minPsr")} htmlFor="in-psr">
            <Input id="in-psr" type="number" min={FLOOR.minPsr} max={0.999} step={0.01} value={form.minPsr} onChange={(e) => set("minPsr", Number(e.target.value))} className="tabular" />
          </Field>
          <label className="flex items-center gap-2 text-[13px] text-text-2">
            <input type="checkbox" checked={form.requireProfitable} onChange={(e) => set("requireProfitable", e.target.checked)} className="size-4 accent-[var(--accent)]" />
            {t("incubation.requireProfitable")}
          </label>
        </fieldset>
        {problems.length > 0 ? (
          <p role="alert" className="text-[13px] leading-relaxed text-critical-text">
            {problems.map((problem) => t(`incubation.problem.${problem}` as MessageKey)).join(" ")}
          </p>
        ) : null}
        <Button type="submit" variant="primary" disabled={fix.isPending || problems.length > 0}>
          <Sprout aria-hidden className="size-3.5" />
          {t("incubation.submit")}
        </Button>
        {fixed ? (
          <p role="status" className="text-[13px] leading-relaxed text-text-2">
            {fill(t(fixed.created ? "incubation.fixedNow" : "incubation.alreadyFixed"), { when: fmt.dateTime(fixed.incubation.fixed_at) })}
          </p>
        ) : null}
        {fix.isError ? problemKind(fix.error) === "persistence-not-configured" ? null : <ProblemAlert error={fix.error} /> : null}
      </form>
    </Card>
  );
}

/** One fixed strategy: what it is, when it was fixed, what it is asked, and its verdict to queue. */
/** What a policy asks, in one line. */
function useAsked() {
  const { t, fmt } = useI18n();
  return (policy: IncubationPolicy) =>
    [
      fill(t("incubation.policySummary"), { days: fmt.number(policy.min_days, 0), trades: fmt.number(policy.min_trades, 0), psr: fmt.number(policy.min_psr, 2) }),
      ...(policy.require_profitable ? [t("incubation.asked.profitable")] : []),
    ].join(" · ");
}

function IncubationItem({ incubation, current, onJudge, judging }: { incubation: Incubation; current: boolean; onJudge: () => void; judging: boolean }) {
  const { t, fmt } = useI18n();
  const strategy = incubation.name ? t(`backtest.strategy.${incubation.name}` as MessageKey) : incubation.definition_hash;
  const asked = useAsked()(incubation.policy);
  return (
    <li aria-current={current ? "true" : undefined} className={cn("-mx-2 flex flex-col gap-2 rounded-md px-2 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4", current && "bg-accent-wash")}>
      <div className="min-w-0">
        <p className="text-text">
          <span className="font-mono font-medium">{incubation.symbol}</span>
          {" · "}
          {strategy}
        </p>
        <p className="text-xs text-muted tabular">
          {fill(t("incubation.fixedOn"), { when: fmt.dateTime(incubation.fixed_at) })}
          {" · "}
          {incubation.profile ?? t("backtest.profile.default")}
        </p>
        <p className="text-xs text-text-2 tabular">{asked}</p>
      </div>
      <div className="shrink-0">
        <Button size="sm" onClick={onJudge} disabled={judging} aria-label={fill(t("incubation.judgeLabel"), { symbol: incubation.symbol, strategy })}>
          <Gavel aria-hidden className="size-3.5" />
          {t("incubation.judge")}
        </Button>
      </div>
    </li>
  );
}

function IncubationList({ selected }: { selected: string | null }) {
  const { t } = useI18n();
  const router = useRouter();
  const incubations = useIncubations();
  const judge = useSubmitIncubationJob();
  const items = incubations.data?.incubations ?? [];
  const unconfigured = problemKind(incubations.error) === "persistence-not-configured";
  // Always a job: the verdict backtests every bar since it was fixed; its page follows it.
  const queue = (id: string) => judge.mutate(id, { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) });

  return (
    <Card title={t("incubation.list")} subtitle={t("incubation.listNote")}>
      {unconfigured ? (
        <p role="alert" className="text-[13px] leading-relaxed text-text-2">
          {t("incubation.off")}
        </p>
      ) : incubations.isLoading ? (
        <Skeleton className="h-32" />
      ) : incubations.isError ? (
        <ProblemAlert error={incubations.error} onRetry={() => void incubations.refetch()} />
      ) : items.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">{t("incubation.empty")}</p>
      ) : (
        <div className="flex flex-col gap-3">
          <ul className="flex flex-col divide-y divide-[var(--border)]">
            {items.map((incubation) => (
              <IncubationItem key={incubation.id} incubation={incubation} current={incubation.id === selected} onJudge={() => queue(incubation.id)} judging={judge.isPending} />
            ))}
          </ul>
          {judge.isError ? <ProblemAlert error={judge.error} /> : null}
        </div>
      )}
    </Card>
  );
}

/** One fixed portfolio: its members and weights, when it was fixed, what it is asked. */
function PortfolioItem({ portfolio, current, onJudge, judging }: { portfolio: PortfolioIncubation; current: boolean; onJudge: () => void; judging: boolean }) {
  const { t, fmt } = useI18n();
  const name = (classic: string) => t(`backtest.strategy.${classic}` as MessageKey);
  const asked = useAsked()(portfolio.policy);
  const symbols = portfolio.members.map((member) => member.symbol).join(" + ");
  return (
    <li aria-current={current ? "true" : undefined} className={cn("-mx-2 flex flex-col gap-2 rounded-md px-2 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4", current && "bg-accent-wash")}>
      <div className="min-w-0">
        <ul className="flex flex-col gap-0.5">
          {portfolio.members.map((member) => (
            <li key={`${member.symbol}-${member.frequency}-${member.definition_hash}`} className="flex items-baseline justify-between gap-3 text-text">
              <span className="min-w-0">
                <span className="font-mono font-medium">{member.symbol}</span>
                {` · ${incubatedStrategy(member, name)}`}
              </span>
              <span className="shrink-0 tabular text-text-2">{fmt.percent(member.weight, 1)}</span>
            </li>
          ))}
        </ul>
        <p className="mt-1 text-xs text-muted tabular">
          {fill(t("incubation.fixedOn"), { when: fmt.dateTime(portfolio.fixed_at) })}
          {" · "}
          {fill(t("portfolioIncubation.capital"), { capital: fmt.number(portfolio.initial_capital, 0) })}
        </p>
        <p className="text-xs text-text-2 tabular">{asked}</p>
      </div>
      <div className="shrink-0">
        <Button size="sm" onClick={onJudge} disabled={judging} aria-label={fill(t("portfolioIncubation.judgeLabel"), { members: symbols })}>
          <Gavel aria-hidden className="size-3.5" />
          {t("incubation.judge")}
        </Button>
      </div>
    </li>
  );
}

/** The portfolios in incubation: fixed from the Laboratory's champion portfolio (ADR-0090). */
function PortfolioList({ selected }: { selected: string | null }) {
  const { t } = useI18n();
  const router = useRouter();
  const portfolios = usePortfolioIncubations();
  const judge = useSubmitPortfolioIncubationJob();
  const items = portfolios.data?.portfolios ?? [];
  const queue = (id: string) => judge.mutate(id, { onSuccess: (job) => router.push(`/jobs?id=${job.id}`) });
  const champions = (
    <Link href={portfolioHref()} className="text-xs text-accent hover:underline">
      {t("portfolioIncubation.toChampions")}
    </Link>
  );

  // Without a database the strategies' list already says what is needed.
  if (problemKind(portfolios.error) === "persistence-not-configured") return null;
  return (
    <Card title={t("portfolioIncubation.list")} subtitle={t("portfolioIncubation.listNote")} actions={champions}>
      {portfolios.isLoading ? (
        <Skeleton className="h-24" />
      ) : portfolios.isError ? (
        <ProblemAlert error={portfolios.error} onRetry={() => void portfolios.refetch()} />
      ) : items.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">{t("portfolioIncubation.empty")}</p>
      ) : (
        <div className="flex flex-col gap-3">
          <ul className="flex flex-col divide-y divide-[var(--border)]">
            {items.map((portfolio) => (
              <PortfolioItem key={portfolio.id} portfolio={portfolio} current={portfolio.id === selected} onJudge={() => queue(portfolio.id)} judging={judge.isPending} />
            ))}
          </ul>
          {judge.isError ? <ProblemAlert error={judge.error} /> : null}
        </div>
      )}
    </Card>
  );
}

/**
 * Incubation (ADR-0074, ADR-0075): fix a strategy so that its record from then on is forward,
 * and judge it on the bars since. The moment is the server's, and nothing fixed can be changed,
 * deleted or fixed again: the clock only runs forward.
 */
function IncubationContent() {
  const { t } = useI18n();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const selected = params.get("id");

  return (
    <>
      <PageHeader title={t("incubation.title")} subtitle={t("incubation.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <FixForm onFixed={(id) => router.replace(`${pathname}?id=${id}`)} />
        <div className="flex min-w-0 flex-col gap-6">
          <IncubationList selected={selected} />
          <PortfolioList selected={params.get("portfolio")} />
        </div>
      </div>
    </>
  );
}

export default function IncubationPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[400px]" />}>
      <IncubationContent />
    </Suspense>
  );
}
