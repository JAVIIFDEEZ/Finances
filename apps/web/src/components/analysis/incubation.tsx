"use client";

import { CheckCircle2, CircleDashed, Minus, OctagonAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Explained } from "@/components/analysis/direction";
import { useI18n } from "@/components/providers";
import { Badge, Card, cn } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { INCUBATION_NOTES, isMet, MIN_DAILY_OBSERVATIONS, neverReaches, notStarted, shortfalls, verdictState, verdictTone, type IncubationCheck, type IncubationPolicy, type IncubationVerdict, type Shortfall } from "@/lib/util/incubation";
import { noteHref } from "@/lib/util/methodology";

export function Figure({ label, value, note, detail }: { label: string; value: string; note?: string; detail?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{note ? <Explained note={note}>{label}</Explained> : label}</dt>
      <dd className="tabular text-text">{value}</dd>
      {detail ? <dd className="text-xs text-muted">{detail}</dd> : null}
    </div>
  );
}

interface Requirement {
  check: IncubationCheck;
  note?: string;
  value: string;
  /** What was asked; `null` when the policy does not ask it (then it is met by default). */
  asked: string | null;
}

/** One requirement of the gate: met or not (said in words, not only in colour), and how far. */
function RequirementRow({ requirement, met }: { requirement: Requirement; met: boolean | null }) {
  const { t } = useI18n();
  const label = t(`incubation.check.${requirement.check}` as MessageKey);
  const asked = requirement.asked !== null;
  const decayed = requirement.check === "not_decayed" && met === false;
  const Icon = !asked ? Minus : met ? CheckCircle2 : decayed ? OctagonAlert : CircleDashed;
  const status = !asked ? "incubation.asked.notRequired" : met ? "incubation.met" : "incubation.notMet";
  return (
    <li className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
      <Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", asked && met ? "text-good-text" : decayed ? "text-critical-text" : "text-muted")} />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
        <p className="min-w-0 text-[13px] text-text">
          {requirement.note ? <Explained note={requirement.note}>{label}</Explained> : label}
          <span className="text-text-2">
            {" · "}
            {t(status)}
          </span>
        </p>
        <p className="text-[13px] tabular text-text sm:text-right">
          {requirement.value}
          {asked ? <span className="block text-xs text-muted">{requirement.asked}</span> : null}
        </p>
      </div>
    </li>
  );
}

/** What the gate reads of a verdict, a strategy's or a portfolio's: the same requirements. */
export type Judged = Pick<
  IncubationVerdict,
  "incubated" | "checks" | "missing" | "days_running" | "trades" | "realized_pnl" | "currency" | "decayed_at" | "days_remaining" | "trades_remaining" | "statistical" | "judged_at"
>;

/** Its result in its currency; without one (members in several), a bare number. */
function useMoney(currency: string | null | undefined) {
  const { fmt } = useI18n();
  return (value: number) => (currency ? fmt.money(value, currency) : fmt.number(value, 2));
}

/**
 * The verdict in one badge and in words: incubated, decayed for good, or what it still
 * misses. ``decayed`` says what to do after a decay, which depends on what was fixed.
 */
export function VerdictSummary({ data, title, subtitle, record, decayed, how }: { data: Judged; title: string; subtitle: string; record: string; decayed: MessageKey; how: string }) {
  const { t, fmt, locale } = useI18n();
  const state = verdictState(data);
  const days = (value: number | null | undefined) => fmt.number(value ?? null, 1);

  const part = (shortfall: Shortfall): string => {
    switch (shortfall.check) {
      case "min_days":
        return fill(t("incubation.part.days"), { days: days(shortfall.days) });
      case "min_trades":
        return fill(t("incubation.part.trades"), { trades: fmt.number(shortfall.trades, 0) });
      case "profitable":
        return t("incubation.part.profitable");
      default:
        return fill(t("incubation.part.edge"), { psr: fmt.number(shortfall.minPsr, 2) });
    }
  };
  const missing = new Intl.ListFormat(locale, { type: "conjunction" }).format(shortfalls(data).map(part));
  const explanation =
    state === "incubated"
      ? fill(t("incubation.explain.incubated"), { days: days(data.days_running), trades: fmt.number(data.trades, 0) })
      : state === "decayed"
        ? fill(t(decayed), { date: fmt.date(data.decayed_at ?? null) })
        : fill(t("incubation.explain.incubating"), { missing });

  return (
    <Card
      title={title}
      subtitle={subtitle}
      actions={
        <Link href={noteHref(how)} className="text-xs text-accent hover:underline">
          {t("incubation.how")}
        </Link>
      }
    >
      <div className="flex flex-col gap-3">
        <div>
          <Badge tone={verdictTone(state)}>{t(`incubation.state.${state}` as MessageKey)}</Badge>
        </div>
        <p className="text-[13px] leading-relaxed text-text">{explanation}</p>
        <p className="text-[13px] leading-relaxed text-text-2">{record}</p>
        <p className="text-xs leading-relaxed text-muted">{t("incubation.informs")}</p>
      </div>
    </Card>
  );
}

/**
 * Each requirement of the gate with how far it still is, what it has done so far (``more``
 * adds figures of its own) and the statistical evidence that decides last.
 */
export function GateDetail({ data, policy, more, note }: { data: Judged; policy: IncubationPolicy; more?: ReactNode; note?: string }) {
  const { t, fmt } = useI18n();
  const evidence = data.statistical;
  const days = (value: number | null | undefined) => fmt.number(value ?? null, 1);
  const money = useMoney(data.currency);
  const runway = evidence.beyond_horizon ? t("incubation.beyond") : fmt.number(evidence.days_remaining ?? null, 0);

  const requirements: Requirement[] = [
    {
      check: "min_days",
      note: INCUBATION_NOTES.gate,
      value: fill(t("incubation.value.days"), { days: days(data.days_running) }),
      asked: fill(t("incubation.asked.days"), { days: fmt.number(policy.min_days, 0) }),
    },
    {
      check: "min_trades",
      note: INCUBATION_NOTES.gate,
      value: fill(t("incubation.value.trades"), { trades: fmt.number(data.trades, 0) }),
      asked: fill(t("incubation.asked.trades"), { trades: fmt.number(policy.min_trades, 0) }),
    },
    {
      check: "not_decayed",
      value: data.decayed_at ? fill(t("incubation.value.decayed"), { date: fmt.date(data.decayed_at) }) : t("incubation.value.notDecayed"),
      asked: fill(t("incubation.asked.decay"), { drawdown: fmt.percent(policy.max_drawdown, 0), loss: fmt.percent(policy.max_loss, 0) }),
    },
    {
      check: "profitable",
      value: money(data.realized_pnl),
      asked: policy.require_profitable ? t("incubation.asked.profitable") : null,
    },
    {
      check: "statistical_edge",
      note: INCUBATION_NOTES.evidence,
      value: fill(t("incubation.value.psr"), { psr: fmt.number(evidence.psr ?? null, 3) }),
      asked: [
        fill(t("incubation.asked.edge"), { psr: fmt.number(evidence.required_psr, 3), sharpe: fmt.number(evidence.benchmark_sharpe, 2) }),
        evidence.family > 1 ? fill(t("incubation.asked.family"), { n: fmt.number(evidence.family, 0), psr: fmt.number(evidence.min_psr, 2) }) : null,
      ]
        .filter(Boolean)
        .join(" "),
    },
  ];

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
      <Card title={t("incubation.requirements")} subtitle={t("incubation.requirementsNote")}>
        <ul className="flex flex-col divide-y divide-[var(--border)]">
          {requirements.map((requirement) => (
            <RequirementRow key={requirement.check} requirement={requirement} met={isMet(data, requirement.check)} />
          ))}
        </ul>
      </Card>

      <div className="flex flex-col gap-6">
        <Card title={t("incubation.record")}>
          <div className="flex flex-col gap-3">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3">
              <Figure label={t("incubation.fig.daysRunning")} value={days(data.days_running)} note={INCUBATION_NOTES.gate} />
              <Figure label={t("incubation.fig.daysRemaining")} value={days(data.days_remaining)} note={INCUBATION_NOTES.gate} />
              <Figure label={t("incubation.fig.trades")} value={fmt.number(data.trades, 0)} note={INCUBATION_NOTES.gate} />
              <Figure label={t("incubation.fig.tradesRemaining")} value={fmt.number(data.trades_remaining, 0)} note={INCUBATION_NOTES.gate} />
              <Figure label={t("incubation.fig.realized")} value={money(data.realized_pnl)} note={INCUBATION_NOTES.gate} />
              {more}
            </dl>
            {note ? <p className="text-xs leading-relaxed text-muted">{note}</p> : null}
          </div>
        </Card>

        <Card title={t("incubation.evidence")} subtitle={fill(t("incubation.evidenceNote"), { sharpe: fmt.number(evidence.benchmark_sharpe, 2) })}>
          <div className="flex flex-col gap-3">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3">
              <Figure label={t("incubation.fig.psr")} value={fmt.number(evidence.psr ?? null, 3)} note={INCUBATION_NOTES.evidence} detail={fill(t("incubation.atLeast"), { value: fmt.number(evidence.required_psr, 3) })} />
              <Figure label={t("incubation.fig.observations")} value={fmt.number(evidence.observations, 0)} note={INCUBATION_NOTES.evidence} />
              <Figure label={t("incubation.fig.minTrackRecord")} value={fmt.number(evidence.min_track_record ?? null, 0)} note={INCUBATION_NOTES.evidence} />
              <Figure label={t("incubation.fig.evidenceRemaining")} value={runway} note={INCUBATION_NOTES.evidence} />
              {evidence.family > 1 ? <Figure label={t("incubation.fig.family")} value={fmt.number(evidence.family, 0)} note={INCUBATION_NOTES.family} /> : null}
            </dl>
            {evidence.short ? (
              <p className="text-[13px] leading-relaxed text-text-2">{fill(t("incubation.short"), { min: fmt.number(MIN_DAILY_OBSERVATIONS, 0) })}</p>
            ) : (
              <>
                {neverReaches(evidence) ? <p className="text-[13px] leading-relaxed text-text-2">{t("incubation.noRunway")}</p> : null}
                <div>
                  <Badge tone={evidence.passes ? "good" : "neutral"}>{t(evidence.passes ? "incubation.passes" : "incubation.notYet")}</Badge>
                </div>
              </>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

/**
 * The verdict of an incubation (ADR-0074, ADR-0075): whether the strategy fixed at a moment
 * stamped by the server has earned its way to real money on the bars since, each requirement
 * with how far it still is, and the statistical evidence that decides last.
 */
export function IncubationResult({ data }: { data: IncubationVerdict }) {
  const { t, fmt } = useI18n();
  const { incubation } = data;
  const strategy = incubation.name ? t(`backtest.strategy.${incubation.name}` as MessageKey) : incubation.definition_hash;
  const record = notStarted(data)
    ? fill(t("incubation.notStarted"), { last: fmt.date(data.last_bar ?? null) })
    : fill(t("incubation.asOf"), { judged: fmt.dateTime(data.judged_at), last: fmt.date(data.last_bar ?? null) });

  return (
    <div className="flex flex-col gap-6">
      <VerdictSummary
        data={data}
        title={t("incubation.verdict")}
        subtitle={[incubation.symbol, strategy, fill(t("incubation.fixedOn"), { when: fmt.dateTime(incubation.fixed_at) })].join(" · ")}
        record={record}
        decayed="incubation.explain.decayed"
        how={INCUBATION_NOTES.gate}
      />
      <GateDetail data={data} policy={incubation.policy} />
    </div>
  );
}
