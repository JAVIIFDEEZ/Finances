"use client";

import { FileText, Sprout } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo } from "react";

import { CorrelationHeatmap, TimeSeriesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Button, Card, ProblemAlert, Stat, StatGrid } from "@/components/ui";
import { useFixPortfolioIncubation } from "@/lib/api/queries";
import { fill } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import {
  currencies,
  formedPoint,
  heldWays,
  memberLabels,
  recordRows,
  sameSourceRows,
  type ChampionPortfolio,
  type PortfolioRecord,
} from "@/lib/util/champions";
import { dossierHref, EVIDENCE_TONE } from "@/lib/util/dossier";
import { noteHref } from "@/lib/util/methodology";
import { fromChampionPortfolio, PORTFOLIO_INCUBATION_NOTE } from "@/lib/util/portfolioIncubation";

function NoteLink({ label, note }: { label: string; note: string }) {
  return (
    <Link href={noteHref(note)} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {label}
    </Link>
  );
}

const header = "px-4 py-2.5 text-right font-medium";

/**
 * Fix the portfolio held, with its weights, to incubate it (ADR-0090): from then on its record
 * is forward. Fixed again, it is the first, its clock untouched.
 */
function Incubate({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const router = useRouter();
  const fix = useFixPortfolioIncubation();
  const incubate = () => fix.mutate(fromChampionPortfolio(data), { onSuccess: ({ portfolio }) => router.push(`/incubation?portfolio=${portfolio.id}`) });
  return (
    <div className="flex flex-col gap-2 border-t hairline pt-4">
      <p className="text-[13px] leading-relaxed text-text-2">
        {fill(t("champions.incubateNote"), { n: fmt.number(data.members.length, 0), way: t(`champions.way.${data.held}`) })}{" "}
        <NoteLink label={t("champions.incubateHow")} note={PORTFOLIO_INCUBATION_NOTE} />
      </p>
      <div>
        <Button variant="primary" onClick={incubate} disabled={fix.isPending}>
          <Sprout aria-hidden className="size-3.5" />
          {t("champions.incubate")}
        </Button>
      </div>
      {fix.isError ? <ProblemAlert error={fix.error} /> : null}
    </div>
  );
}

/** Today's judgement of the portfolio held, with what it rests on. */
function Judgement({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const held = data.held === "hrp" ? data.hrp : data.equal;
  const psr = held?.forward?.significance.psr ?? null;
  return (
    <Card title={t("champions.today")} subtitle={t("dossier.notAdvice")}>
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-2">
          <div>
            <Badge tone={EVIDENCE_TONE[data.evidence]}>{t(`champions.evidence.${data.evidence}`)}</Badge>
          </div>
          <p className="text-[13px] leading-relaxed text-text-2">
            {fill(t(`champions.evidenceNote.${data.evidence}`), {
              sessions: fmt.number(data.forward_sessions, 0),
              psr: fmt.number(psr, 3),
              confidence: fmt.number(data.confidence, 2),
              refute: fmt.number(1 - data.confidence, 2),
            })}{" "}
            {t(data.held === "hrp" ? "champions.judgedHrp" : "champions.judgedEqual")}{" "}
            <NoteLink label="PSR" note="forward_evidence" />
          </p>
        </div>
        <StatGrid>
          <Stat label={t("champions.sessions")} value={fmt.number(data.sessions, 0)} detail={t("champions.sessionsDetail")} />
          <Stat label={t("champions.formed")} value={fmt.date(data.formed)} detail={t("champions.formedDetail")} />
          <Stat label={t("champions.forward")} value={fmt.number(data.forward_sessions, 0)} detail={t("champions.forwardDetail")} />
          <Stat label={t("champions.averageCorrelation")} value={fmt.number(data.average_correlation ?? null, 2)} detail={t("champions.averageCorrelationDetail")} />
          <Stat label={t("champions.currencies")} value={currencies(data.members).join(" · ")} detail={t("champions.currenciesDetail")} />
        </StatGrid>
        <Incubate data={data} />
      </div>
    </Card>
  );
}

/** The portfolio held and each strategy alone, from one, with where it was formed marked. */
function Curve({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const labels = useMemo(() => memberLabels(data.members), [data.members]);
  const held = data.held === "hrp" && data.hrp ? data.hrp : data.equal;
  const name = fill(t("champions.line"), { way: t(`champions.way.${data.held}`) });
  // Colour follows the member, in its order; the portfolio is drawn in ink, apart from them.
  const lines = useMemo(
    () => [
      { name, color: tokens.text, points: held.curve },
      ...data.members.map((member, index) => ({ name: labels[index] ?? "", color: seriesColor(tokens, index), points: member.values })),
    ],
    [name, tokens, held.curve, data.members, labels],
  );
  const formed = formedPoint(held.curve, data.formed);
  const marks = useMemo(() => (formed ? [{ ...formed, label: t("champions.formedMark") }] : []), [formed, t]);
  return (
    <Card title={t("champions.curve")} subtitle={t("champions.curveNote")}>
      <TimeSeriesChart label={t("champions.curve")} format={(value) => fmt.number(value, 2)} reference={1} lines={lines} marks={marks} />
    </Card>
  );
}

function RecordCells({ record }: { record: PortfolioRecord }) {
  const { fmt } = useI18n();
  const { sharpe, low, high, psr, bars } = record.significance;
  return (
    <>
      <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(bars, 0)}</td>
      <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(record.total_return, 1)}</td>
      <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(sharpe ?? null, 2)}</td>
      <td className="whitespace-nowrap px-4 py-2.5 text-right tabular text-text-2">{low == null || high == null ? "—" : `${fmt.number(low, 2)} – ${fmt.number(high, 2)}`}</td>
      <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(psr ?? null, 3)}</td>
      <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.percent(record.max_drawdown, 1)}</td>
    </>
  );
}

/** Each way of holding them, before it could be formed and after, with how concentrated it is. */
function Ways({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const ways = heldWays(data);
  return (
    <Card title={t("champions.ways")} subtitle={t("champions.waysNote")} padded={false}>
      {/* Relative: a hidden header stays inside the scroll, not past the page. */}
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[980px] text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">
                <NoteLink label={t("champions.col.way")} note="champion_portfolio" />
              </th>
              <th className="px-4 py-2.5 font-medium">{t("champions.col.window")}</th>
              <th className={header}>{t("champions.col.sessions")}</th>
              <th className={header}>{t("champions.col.return")}</th>
              <th className={header}>
                <NoteLink label={t("champions.col.sharpe")} note="sharpe_interval" />
              </th>
              <th className={header}>{t("champions.col.interval")}</th>
              <th className={header}>
                <NoteLink label={t("champions.col.psr")} note="probabilistic_sharpe" />
              </th>
              <th className={header}>
                <NoteLink label={t("champions.col.drawdown")} note="drawdown" />
              </th>
              <th className={header}>
                <NoteLink label={t("champions.col.bets")} note="effective_assets" />
              </th>
              <th className={header}>
                <NoteLink label={t("champions.col.diversification")} note="diversification_ratio" />
              </th>
            </tr>
          </thead>
          <tbody>
            {ways.flatMap(({ way, held }) =>
              recordRows(held).map((row, index) => (
                <tr key={`${way}-${row.window}`} className="border-b hairline last:border-0">
                  <td className="whitespace-nowrap px-4 py-2.5 font-medium text-text">{index === 0 ? t(`champions.way.${way}`) : ""}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-text-2">{t(`champions.window.${row.window}`)}</td>
                  {row.record ? (
                    <RecordCells record={row.record} />
                  ) : (
                    <td colSpan={6} className="px-4 py-2.5 text-right text-text-2">
                      {t("champions.noForward")}
                    </td>
                  )}
                  <td className="px-4 py-2.5 text-right tabular text-text">{index === 0 ? fmt.number(held.effective_bets, 2) : ""}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{index === 0 ? fmt.number(held.diversification ?? null, 2) : ""}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** What each strategy did alone on the same sessions, and its weight in each portfolio. */
function Members({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const labels = memberLabels(data.members);
  const weight = (weights: readonly number[] | undefined, index: number) => fmt.percent(weights?.[index] ?? null, 1);
  return (
    <Card title={t("champions.members")} subtitle={t("champions.membersNote")} padded={false}>
      {/* Relative: a hidden header stays inside the scroll, not past the page. */}
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[960px] text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">{t("champions.col.member")}</th>
              <th className="px-4 py-2.5 font-medium">{t("champions.col.currency")}</th>
              <th className={header}>
                <NoteLink label={t("champions.col.weightHrp")} note="champion_portfolio" />
              </th>
              <th className={header}>{t("champions.col.weightEqual")}</th>
              <th className="px-4 py-2.5 font-medium">
                <NoteLink label={t("champions.col.reserve")} note="dossier_reproduced" />
              </th>
              <th className={header}>{t("champions.col.before")}</th>
              <th className={header}>{t("champions.col.after")}</th>
              <th className={header}>
                <NoteLink label={t("champions.col.afterPsr")} note="probabilistic_sharpe" />
              </th>
              {/* Sticky: the action stays in sight while the figures scroll beneath it. */}
              <th className="sticky right-0 bg-surface px-2 py-2.5">
                <span className="sr-only">{t("laboratory.col.actions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {data.members.map((member, index) => {
              const label = labels[index] ?? "";
              const open = fill(t("champions.dossierTitle"), { member: label });
              return (
                <tr key={`${member.strategy.search_id}-${member.strategy.definition_hash}`} className="border-b hairline last:border-0">
                  <td className="whitespace-nowrap px-4 py-2.5">
                    <span className="flex items-center gap-2 font-medium text-text">
                      <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ backgroundColor: seriesColor(tokens, index) }} />
                      <span className="font-mono">{label}</span>
                    </span>
                    <span className="block font-mono text-xs text-text-2">{member.strategy.definition_hash}</span>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-text-2">{member.currency}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{weight(data.hrp?.weights, index)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{weight(data.equal.weights, index)}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={member.reproduced ? "good" : "warning"}>{t(member.reproduced ? "champions.reproduced" : "champions.notReproduced")}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.signedPercent(member.in_sample.total_return, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(member.forward?.total_return ?? null, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(member.forward?.significance.psr ?? null, 3)}</td>
                  <td className="sticky right-0 whitespace-nowrap bg-surface px-2 py-2.5 text-right">
                    <Link
                      href={dossierHref(member.strategy)}
                      aria-label={open}
                      title={open}
                      className="inline-flex h-7 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-text-2 transition-colors hover:bg-surface-2 hover:text-text pointer-coarse:h-[40px] pointer-coarse:px-3"
                    >
                      <FileText aria-hidden className="size-3.5" />
                      <span className="hidden 2xl:inline">{t("laboratory.saved.dossier")}</span>
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** How much the members move together, and the pairs that are one source of return. */
function Sources({ data }: { data: ChampionPortfolio }) {
  const { t, fmt } = useI18n();
  const labels = useMemo(() => memberLabels(data.members), [data.members]);
  const pairs = useMemo(() => sameSourceRows(data), [data]);
  const threshold = fmt.number(data.threshold, 2);
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(280px,2fr)]">
      <Card title={t("champions.correlation")}>
        <CorrelationHeatmap labels={labels} values={data.correlation} label={t("champions.correlation")} />
      </Card>
      <Card title={t("champions.sameSource")} subtitle={fill(t("champions.sameSourceNote"), { threshold })}>
        {pairs.length === 0 ? (
          <p className="text-[13px] leading-relaxed text-text-2">{fill(t("champions.sameSourceNone"), { threshold })}</p>
        ) : (
          <ul className="flex flex-col divide-y divide-[var(--border)]">
            {pairs.map((pair) => (
              <li key={`${pair.first}-${pair.second}`} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-[13px]">
                <span className="font-mono text-text">{`${pair.first} ↔ ${pair.second}`}</span>
                <Badge tone="warning">{fmt.number(pair.correlation, 2)}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

/**
 * Saved strategies of several markets held together (ADR-0089): today's judgement, the curve
 * of the portfolio and of each strategy, each way of holding them before and after it was
 * formed, the members alone, and how much they move together.
 */
export function ChampionPortfolioView({ data }: { data: ChampionPortfolio }) {
  return (
    <div className="flex flex-col gap-6">
      <Judgement data={data} />
      <Curve data={data} />
      <Ways data={data} />
      <Members data={data} />
      <Sources data={data} />
    </div>
  );
}
