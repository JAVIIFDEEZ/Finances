"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { LuckOfTheSearch } from "@/components/analysis/luck";
import { NullDistribution } from "@/components/analysis/nullDistribution";
import { Explained } from "@/components/analysis/robustness";
import { StepLinesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card, Stat, StatGrid } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { backtestHref } from "@/lib/util/backtest";
import { mainWeakness, roundSummaries, searchSeries, shortHash, standingTone, tally, type Candidate, type Laboratory } from "@/lib/util/laboratory";
import { noteHref } from "@/lib/util/methodology";
import { findingValues } from "@/lib/util/robustness";
import { describeStrategy } from "@/lib/util/strategy";

/** The fitness terms a candidate's detail lists, in the order the score adds them. */
const FITNESS_TERMS = ["out_of_sample", "in_sample", "overfit_gap", "trade_penalty", "turnover_penalty", "complexity_penalty"] as const;

/**
 * What the Laboratory found (ADR-0060, ADR-0061): how much it tried, how many candidates were
 * robust and how many the holdout validated, each candidate with its definition and figures,
 * and the search generation by generation, its chart with a table beside it. Nothing here is
 * a recommendation: a validated strategy is one that luck does not explain on the holdout.
 */
export function LaboratoryResult({ data, symbol }: { data: Laboratory; symbol?: string }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const counts = tally(data);
  const level = fmt.percent(data.settings.holdout_level, 0);
  const summary =
    counts.validated > 0 ? fill(t("laboratory.some"), { count: fmt.number(counts.validated, 0), level }) : counts.robust > 0 ? t("laboratory.none") : t("laboratory.noRobust");
  const series = searchSeries(data);
  const lines = useMemo(
    () => [
      { name: t("laboratory.best"), color: seriesColor(tokens, 0), values: series.best },
      { name: t("laboratory.mean"), color: seriesColor(tokens, 1), values: series.mean },
    ],
    [t, tokens, series.best, series.mean],
  );
  const format = useMemo(() => (value: number) => fmt.number(value, 2), [fmt]);

  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("laboratory.result")}
        subtitle={`${t(`laboratory.preset.${data.settings.preset}` as MessageKey)} · ${t(`laboratory.direction.${data.settings.direction}` as MessageKey)}`}
        actions={
          <Link href={noteHref("laboratory")} className="text-xs text-accent hover:underline">
            {t("laboratory.how.notes")}
          </Link>
        }
      >
        <StatGrid>
          <Stat label={t("laboratory.tried")} value={fmt.number(data.tried, 0)} detail={fill(t("laboratory.refused"), { count: fmt.number(data.refused, 0) })} />
          <Stat label={t("laboratory.rounds")} value={fmt.number(data.rounds, 0)} />
          <Stat label={t("laboratory.tested")} value={fmt.number(counts.tested, 0)} />
          <Stat label={t("laboratory.robust")} value={fmt.number(counts.robust, 0)} />
          <Stat label={t("laboratory.validated")} value={fmt.number(counts.validated, 0)} />
          <Stat label={t("laboratory.holdoutStart")} value={fmt.date(data.holdout_start)} />
        </StatGrid>
        <p
          role="note"
          className={
            counts.validated > 0
              ? "mt-4 rounded-md bg-[color-mix(in_srgb,var(--good)_14%,transparent)] px-3 py-2 text-[13px] leading-relaxed text-text"
              : "mt-4 rounded-md bg-surface-2 px-3 py-2 text-[13px] leading-relaxed text-text"
          }
        >
          {summary}
        </p>
      </Card>

      <Card title={t("laboratory.candidates")} subtitle={t("laboratory.candidatesNote")} padded={false}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">{t("laboratory.col.order")}</th>
                <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
                <th className="px-4 py-2.5 font-medium">{t("laboratory.col.standing")}</th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <Explained note="laboratory_fitness">{t("laboratory.col.fitness")}</Explained>
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <Explained note="robustness_score">{t("laboratory.col.score")}</Explained>
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <Explained note="permutation">{t("laboratory.col.selection")}</Explained>
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <Explained note="sharpe_interval">{t("laboratory.col.holdoutSharpe")}</Explained>
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <Explained note="holdout_confirmation">{t("laboratory.col.holdoutP")}</Explained>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.candidates.map((candidate, index) => (
                <tr key={candidate.definition_hash} className="border-b hairline last:border-0">
                  <td className="px-4 py-2.5 tabular text-text-2">{index + 1}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-text">{shortHash(candidate.definition_hash)}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={standingTone(candidate.standing)}>{t(`laboratory.standing.${candidate.standing}` as MessageKey)}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(candidate.fitness.value ?? null, 2)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fill(t("robustness.score"), { score: candidate.verdict.score })}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(candidate.permutation.p_value ?? null, 3)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(candidate.holdout.sharpe ?? null, 2)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(candidate.confirmation?.p_value ?? null, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex flex-col border-t hairline">
          {data.candidates.map((candidate, index) => (
            <CandidateDetail key={candidate.definition_hash} candidate={candidate} order={index + 1} symbol={symbol} />
          ))}
        </div>
      </Card>

      <Card
        title={t("laboratory.search")}
        subtitle={t("laboratory.searchNote")}
        actions={
          <Link href={noteHref("genetic_search")} className="text-xs text-accent hover:underline">
            {t("methodology.link")}
          </Link>
        }
      >
        <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(240px,1fr)]">
          <StepLinesChart steps={series.labels} lines={lines} format={format} label={t("laboratory.search")} stepName={t("laboratory.generation")} />
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="py-2 pr-3 font-medium">{t("laboratory.round")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("laboratory.generations")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("laboratory.best")}</th>
                <th className="py-2 text-right font-medium">{t("laboratory.evaluations")}</th>
              </tr>
            </thead>
            <tbody>
              {roundSummaries(data).map((round) => (
                <tr key={round.round} className="border-b hairline last:border-0">
                  <td className="py-2 pr-3 tabular text-text">{round.round}</td>
                  <td className="py-2 pr-3 text-right tabular text-text-2">{fmt.number(round.generations, 0)}</td>
                  <td className="py-2 pr-3 text-right tabular text-text">{fmt.number(round.best, 2)}</td>
                  <td className="py-2 text-right tabular text-text-2">{fmt.number(round.evaluations, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

/** A candidate opened: its definition, what the gate and the holdout said, its fitness and where it traded. */
function CandidateDetail({ candidate, order, symbol }: { candidate: Candidate; order: number; symbol?: string }) {
  const { t, fmt } = useI18n();
  const [open, setOpen] = useState(false);
  const definition = describeStrategy(candidate.strategy, t, fmt);
  const confirmation = candidate.confirmation;
  const holdoutTest = !confirmation
    ? t("laboratory.notTested")
    : confirmation.p_value == null
      ? t("laboratory.noTrades")
      : fill(t("laboratory.confirmation"), {
          permutations: fmt.number(confirmation.permutations, 0),
          rivals: fmt.number(confirmation.rivals, 0),
          p: fmt.number(confirmation.p_value, 3),
          level: fmt.number(confirmation.level, 2),
        });
  // Why it is not robust: its main weakness, with its figure (none for a robust one).
  const weakness = mainWeakness(candidate);
  const reason = weakness ? fill(t(`finding.${weakness}` as MessageKey), findingValues(weakness, candidate, fmt)) : null;
  const stretches = [
    ["laboratory.searched", candidate.searched],
    ["laboratory.holdout", candidate.holdout],
  ] as const;

  return (
    <details className="group border-b hairline px-4 py-3 last:border-0" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-[13px] text-text">
        <span className="tabular text-text-2">{order}</span>
        <span className="font-mono text-xs">{shortHash(candidate.definition_hash)}</span>
        <Badge tone={standingTone(candidate.standing)}>{t(`laboratory.standing.${candidate.standing}` as MessageKey)}</Badge>
      </summary>
      <div className="mt-3 flex flex-col gap-4">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-[13px] sm:grid-cols-[max-content_minmax(0,1fr)]">
          {definition.map(([label, text]) => (
            <div key={label} className="contents">
              <dt className="text-xs text-muted sm:pt-0.5">{label}</dt>
              <dd className="break-words font-mono text-xs text-text">{text}</dd>
            </div>
          ))}
        </dl>
        <Link href={backtestHref(candidate.strategy, symbol)} className="self-start text-xs text-accent hover:underline">
          {t("laboratory.tryIt")}
        </Link>
        <p className="text-[13px] leading-relaxed text-text-2">
          {fill(t("laboratory.verdict"), { verdict: t(`robustness.verdict.${candidate.verdict.verdict}` as MessageKey), score: candidate.verdict.score })}
          {reason ? ` ${fill(t("laboratory.reason"), { reason })}` : ""} {holdoutTest}
        </p>
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div>
            <p className="text-xs font-medium text-text-2">
              <Explained note="laboratory_fitness">{t("laboratory.fitness")}</Explained>
            </p>
            <table className="mt-1 w-full text-[13px]">
              <tbody>
                <tr className="border-b hairline">
                  <td className="py-1.5 pr-3 font-medium text-text">{t("laboratory.fitness.value")}</td>
                  <td className="py-1.5 text-right tabular font-medium text-text">{fmt.number(candidate.fitness.value ?? null, 2)}</td>
                </tr>
                {FITNESS_TERMS.map((term) => (
                  <tr key={term} className="border-b hairline">
                    <td className="py-1.5 pr-3 text-text-2">{t(`laboratory.fitness.${term}` as MessageKey)}</td>
                    <td className="py-1.5 text-right tabular text-text">{fmt.number(candidate.fitness[term] ?? null, 2)}</td>
                  </tr>
                ))}
                <tr className="last:border-0">
                  <td className="py-1.5 pr-3 text-text-2">{t("laboratory.fitness.trades")}</td>
                  <td className="py-1.5 text-right tabular text-text">{fmt.number(candidate.fitness.trades, 0)}</td>
                </tr>
              </tbody>
            </table>
            {candidate.fitness.degenerate ? <p className="mt-1 text-xs text-muted">{t("laboratory.fitness.degenerate")}</p> : null}
          </div>
          <div className="min-w-0">
            <p className="text-xs font-medium text-text-2">{t("laboratory.stretches")}</p>
            <div className="overflow-x-auto">
              <table className="mt-1 w-full min-w-[360px] text-[13px]">
                <thead className="text-left text-xs text-text-2">
                  <tr className="border-b hairline">
                    <th className="py-1.5 pr-3 font-medium" />
                    <th className="py-1.5 pr-3 text-right font-medium">{t("laboratory.return")}</th>
                    <th className="py-1.5 pr-3 text-right font-medium">{t("laboratory.sharpe")}</th>
                    <th className="py-1.5 pr-3 text-right font-medium">{t("laboratory.drawdown")}</th>
                    <th className="py-1.5 text-right font-medium">{t("laboratory.trades")}</th>
                  </tr>
                </thead>
                <tbody>
                  {stretches.map(([label, stretch]) => (
                    <tr key={label} className="border-b hairline last:border-0">
                      <td className="py-1.5 pr-3 text-text-2">
                        {t(label)}
                        <span className="block text-xs text-muted tabular">{`${fmt.date(stretch.start)} – ${fmt.date(stretch.end)}`}</span>
                      </td>
                      <td className="py-1.5 pr-3 text-right tabular text-text">{fmt.percent(stretch.total_return, 1)}</td>
                      <td className="py-1.5 pr-3 text-right tabular text-text">{fmt.number(stretch.sharpe ?? null, 2)}</td>
                      <td className="py-1.5 pr-3 text-right tabular text-text">{fmt.percent(stretch.max_drawdown ?? null, 1)}</td>
                      <td className="py-1.5 text-right tabular text-text">{fmt.number(stretch.trades, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
        {open ? (
          <div>
            <p className="text-xs font-medium text-text-2">
              <Explained note="permutation">{t("laboratory.null")}</Explained>
            </p>
            <div className="mt-2 grid grid-cols-1 gap-6 lg:grid-cols-2">
              {(
                [
                  ["laboratory.null.searched", candidate.permutation],
                  ["laboratory.null.holdout", confirmation],
                ] as const
              ).map(([title, test]) =>
                test ? (
                  <section key={title} aria-label={t(title)} className="min-w-0">
                    <p className="mb-1 text-xs text-muted">{t(title)}</p>
                    <NullDistribution test={test} label={`${t("null.chart")} · ${t(title)}`} height={200} />
                  </section>
                ) : null,
              )}
            </div>
            <section aria-label={t("laboratory.luck")} className="mt-4 min-w-0 lg:max-w-[50%]">
              <p className="mb-1 text-xs font-medium text-text-2">
                <Explained note="deflated_sharpe">{t("laboratory.luck")}</Explained>
              </p>
              <LuckOfTheSearch deflated={candidate.deflated} label={`${t("luck.chart")} · ${shortHash(candidate.definition_hash)}`} height={200} />
            </section>
          </div>
        ) : null}
      </div>
    </details>
  );
}
