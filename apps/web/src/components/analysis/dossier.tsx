"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useMemo } from "react";

import { TimeSeriesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card, Stat, StatGrid } from "@/components/ui";
import { fill } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { EVIDENCE_TONE, holdoutRows, strategyRules, stretchLines, STRETCHES, type Dossier, type DossierPeriod } from "@/lib/util/dossier";
import { noteHref } from "@/lib/util/methodology";

const STANDING_TONE = { validated: "good", candidate: "warning" } as const;

function NoteLink({ label, note }: { label: string; note: string }) {
  return (
    <Link href={noteHref(note)} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {label}
    </Link>
  );
}

function Rows({ rows }: { rows: readonly (readonly [string, string])[] }) {
  return (
    <dl className="divide-y hairline text-[13px]">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
          <dt className="text-text-2">{label}</dt>
          <dd className="text-right tabular text-text">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Who the strategy is: its market, its rules and the search that found it. */
function Identity({ data }: { data: Dossier }) {
  const { t, fmt } = useI18n();
  const { strategy, search } = data;
  const rules = strategyRules(strategy.strategy);
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(280px,2fr)]">
      <Card
        title={t("dossier.rules")}
        subtitle={`${strategy.symbol} · ${strategy.frequency} · ${fill(t("dossier.found"), { when: fmt.date(strategy.recorded_at) })}`}
        actions={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone="neutral" icon={false}>
              <span className="font-mono">{strategy.definition_hash}</span>
            </Badge>
            <Badge tone={STANDING_TONE[strategy.standing]}>{t(`laboratory.standing.${strategy.standing}`)}</Badge>
          </span>
        }
      >
        <div className="flex flex-col gap-4">
          {rules.map((block) => (
            <div key={block.side} className="flex flex-col gap-1.5">
              <p className="text-xs font-medium text-text-2">
                {t(`dossier.side.${block.side}`)} <span className="font-mono text-muted">· {block.combine}</span>
              </p>
              <ul className="flex flex-wrap gap-1.5">
                {block.conditions.map((condition, index) => (
                  <li key={`${block.side}-${index}`} className="max-w-full break-words rounded-md border hairline bg-surface-2 px-2 py-1 font-mono text-xs text-text">
                    {condition}
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <p className="text-xs leading-relaxed text-muted">{fill(t("dossier.rulesNote"), { combine: "AND / OR / k/N" })}</p>
        </div>
      </Card>
      <Card title={t("dossier.searchCard")} subtitle={fill(t("dossier.found"), { when: fmt.dateTime(search.recorded_at) })} padded={false}>
        <Rows
          rows={[
            [t("dossier.search.preset"), `${search.preset} · ${search.seed}`],
            [t("dossier.search.trials"), fill(t("dossier.search.trialsValue"), { tried: fmt.number(search.tried, 0), prior: fmt.number(search.prior_tried, 0) })],
            [t("dossier.search.gated"), fmt.number(search.gated, 0)],
            [t("dossier.search.bars"), `${fmt.date(search.start)} – ${fmt.date(search.end)}`],
            [t("dossier.search.holdout"), `${fmt.date(search.holdout_start)} – ${fmt.date(search.end)}`],
          ]}
        />
      </Card>
    </div>
  );
}

/** Today's judgement: what the bars since say, and whether the holdout is reproduced. */
function Judgement({ data }: { data: Dossier }) {
  const { t, fmt } = useI18n();
  const since = data.periods.find((period) => period.stretch === "since");
  const psr = since?.psr ?? null;
  const needed =
    since?.bars_needed == null
      ? t("dossier.neverNeeded")
      : fill(t("dossier.needed"), { bars: fmt.number(since.bars_needed, 0) });
  const profile = data.profile ?? t("backtest.profile.default");
  return (
    <Card title={t("dossier.today")} subtitle={t("dossier.notAdvice")}>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="flex flex-col gap-2">
          <div>
            <Badge tone={EVIDENCE_TONE[data.evidence]}>{t(`dossier.evidence.${data.evidence}`)}</Badge>
          </div>
          <p className="text-[13px] leading-relaxed text-text-2">
            {fill(t(`dossier.evidenceNote.${data.evidence}`), {
              psr: fmt.number(psr, 3),
              confidence: fmt.number(data.confidence, 2),
              refute: fmt.number(1 - data.confidence, 2),
              needed,
            })}{" "}
            <NoteLink label="PSR" note="forward_evidence" />
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <div>
            <Badge tone={data.reproduced ? "good" : "warning"}>{t(data.reproduced ? "dossier.reproduced" : "dossier.notReproduced")}</Badge>
          </div>
          <p className="text-[13px] leading-relaxed text-text-2">
            {fill(t(data.reproduced ? "dossier.reproducedNote" : "dossier.notReproducedNote"), { profile })}{" "}
            <NoteLink label={t("methodology.title")} note="dossier_reproduced" />
          </p>
        </div>
      </div>
    </Card>
  );
}

function neededText(period: DossierPeriod, t: ReturnType<typeof useI18n>["t"], number: (value: number) => string): string {
  if (period.bars_needed == null) return "—";
  return period.bars_needed <= period.bars ? t("dossier.claimed") : number(period.bars_needed);
}

/** The curve by stretch, with each stretch's figures in a table beside it. */
function Stretches({ data }: { data: Dossier }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const money = useMemo(() => (value: number) => fmt.money(value, data.currency), [fmt, data.currency]);
  // Colour follows the stretch, never the order in which it is drawn.
  const lines = useMemo(
    () =>
      stretchLines(data.equity, data.periods).map((line) => ({
        name: t(`dossier.stretch.${line.stretch}`),
        color: seriesColor(tokens, STRETCHES.indexOf(line.stretch)),
        points: line.points,
      })),
    [data.equity, data.periods, t, tokens],
  );
  const profile = data.profile ?? t("backtest.profile.default");
  return (
    <>
      <Card title={t("dossier.curve")} subtitle={t("dossier.curveNote")}>
        <TimeSeriesChart label={t("dossier.curve")} format={money} reference={data.initial_capital} lines={lines} />
      </Card>
      <Card title={t("dossier.stretches")} subtitle={fill(t("dossier.stretchesNote"), { capital: money(data.initial_capital), profile })} padded={false}>
        {/* Relative: a hidden header stays inside the scroll, not past the page. */}
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-[860px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">
                  <NoteLink label={t("dossier.col.stretch")} note="strategy_dossier" />
                </th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.bars")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.trades")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.return")}</th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <NoteLink label={t("dossier.col.buyHold")} note="buy_and_hold" />
                </th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.sharpe")}</th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <NoteLink label={t("dossier.col.drawdown")} note="drawdown" />
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <NoteLink label={t("dossier.col.psr")} note="probabilistic_sharpe" />
                </th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <NoteLink label={t("dossier.col.needed")} note="min_track_record" />
                </th>
              </tr>
            </thead>
            <tbody>
              {data.periods.map((period) => (
                <tr key={period.stretch} className="border-b hairline last:border-0">
                  <td className="whitespace-nowrap px-4 py-2.5">
                    <span className="flex items-center gap-2 font-medium text-text">
                      <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ backgroundColor: seriesColor(tokens, STRETCHES.indexOf(period.stretch)) }} />
                      {t(`dossier.stretch.${period.stretch}`)}
                    </span>
                    <span className="block text-xs text-text-2 tabular">{`${fmt.date(period.start)} – ${fmt.date(period.end)}`}</span>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(period.bars, 0)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(period.trades, 0)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(period.total_return, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.signedPercent(period.buy_and_hold ?? null, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(period.sharpe ?? null, 2)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.percent(period.max_drawdown ?? null, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(period.psr ?? null, 3)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{neededText(period, t, (value) => fmt.number(value, 0))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

/** The holdout as the registry kept it beside the holdout measured again. */
function Holdout({ data }: { data: Dossier }) {
  const { t, fmt } = useI18n();
  const rows = holdoutRows(data);
  const show = (figure: string, value: number | null) =>
    figure === "return" ? fmt.signedPercent(value, 2) : figure === "trades" ? fmt.number(value, 0) : fmt.number(value, 3);
  const { strategy } = data;
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
      <Card title={t("dossier.judged")} subtitle={`${fmt.date(strategy.holdout_start)} – ${fmt.date(strategy.end)}`}>
        <StatGrid>
          <Stat label={t("laboratory.col.robustness")} value={fill(t("robustness.score"), { score: strategy.score })} />
          <Stat label={t("laboratory.col.fitness")} value={fmt.number(strategy.fitness, 2)} />
          <Stat label={t("laboratory.col.holdoutSharpe")} value={fmt.number(strategy.holdout_sharpe ?? null, 2)} />
        </StatGrid>
      </Card>
      <Card title={t("dossier.holdout")} padded={false}>
        {/* Relative: a hidden header stays inside the scroll, not past the page. */}
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-[420px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">
                  <NoteLink label={t("dossier.col.figure")} note="laboratory_holdout" />
                </th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.kept")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("dossier.col.measured")}</th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <span className="sr-only">{t("dossier.same")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.figure} className="border-b hairline last:border-0">
                  <td className="px-4 py-2.5 text-text-2">{t(`dossier.figure.${row.figure}`)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{show(row.figure, row.kept)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{show(row.figure, row.measured)}</td>
                  <td className="px-4 py-2.5 text-right">
                    <Badge tone={row.same ? "good" : "warning"}>{t(row.same ? "dossier.same" : "dossier.moved")}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

/** The owner's incubations of it on the same market: the only forward record that counts. */
function Incubations({ data }: { data: Dossier }) {
  const { t, fmt } = useI18n();
  return (
    <Card title={t("dossier.incubations")} subtitle={t("dossier.incubationsNote")}>
      {data.incubations.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">{t("dossier.incubationsNone")}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-[var(--border)]">
          {data.incubations.map((incubation) => (
            <li key={incubation.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-[13px]">
              <span className="tabular text-text">
                <span className="font-mono font-medium">{incubation.symbol}</span>
                {` · ${fill(t("dossier.incubatedOn"), { when: fmt.dateTime(incubation.fixed_at) })}`}
              </span>
              <Link href={`/incubation?id=${incubation.id}`} className="inline-flex items-center gap-1 text-accent hover:underline">
                {t("dossier.openIncubation")}
                <ArrowUpRight aria-hidden className="size-3.5" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/**
 * A saved strategy's dossier (ADR-0088): who it is, today's judgement, the curve and figures
 * of each stretch, its holdout kept beside its holdout measured again, and its incubations.
 */
export function StrategyDossierView({ data }: { data: Dossier }) {
  return (
    <div className="flex flex-col gap-6">
      <Judgement data={data} />
      <Identity data={data} />
      <Stretches data={data} />
      <Holdout data={data} />
      <Incubations data={data} />
    </div>
  );
}
