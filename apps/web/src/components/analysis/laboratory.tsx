"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { NullDistribution } from "@/components/analysis/nullDistribution";
import { useI18n } from "@/components/providers";
import { CorrelationHeatmap, LuckChart, ParetoChart } from "@/components/charts/charts";
import { Badge, Card, Field, Select, Stat, StatGrid } from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { bookView, frontierRows, luckCandidates, nearMisses, searchTrials, type BookLine, type NearMissRow } from "@/lib/util/laboratory";
import { noteHref } from "@/lib/util/methodology";

export type Laboratory = Schemas["LaboratoryOut"];
type Standing = Laboratory["gated"][number]["standing"];

const TONE: Record<Standing, "good" | "warning" | "neutral"> = {
  validated: "good",
  candidate: "warning",
  rejected: "neutral",
};

const LUCK_NOTE = noteHref("laboratory_luck");

const NEAR_MISS_NOTE = noteHref("laboratory_near_miss");

const FRONTIER_NOTE = noteHref("laboratory_frontier");

const BOOK_NOTE = noteHref("laboratory_book");

const HOLDINGS_NOTE = noteHref("laboratory_book_holdings");
/** How sure a Sharpe ratio on the holdout is, and how concentrated a portfolio of the book is. */
const SHARPE_INTERVAL_NOTE = noteHref("sharpe_interval");
const PSR_NOTE = noteHref("probabilistic_sharpe");
const EFFECTIVE_NOTE = noteHref("effective_assets");
const DIVERSIFICATION_NOTE = noteHref("diversification_ratio");

/**
 * The rejected candidates one obstacle alone kept from robust, closest first (ADR-0078). They
 * stay rejected: the card shows the distance, and moves no verdict and no threshold.
 */
function NearMissesCard({ data }: { data: Laboratory }) {
  const { t, fmt } = useI18n();
  const misses = useMemo(() => nearMisses(data.gated), [data.gated]);
  if (misses.length === 0) return null;
  const measured = (miss: NearMissRow, value: number | null, stable: boolean) => {
    if (miss.obstacle === "instability") return t(stable ? "laboratory.nearMiss.stable" : "laboratory.nearMiss.unstable");
    if (miss.obstacle === "overfitting") return fmt.percent(value, 0);
    return fmt.number(value, 0);
  };
  const asked = (miss: NearMissRow) => {
    if (miss.obstacle === "overfitting") return `≤ ${measured(miss, miss.required, true)}`;
    if (miss.obstacle === "score") return `≥ ${measured(miss, miss.required, true)}`;
    return measured(miss, miss.required, true);
  };
  return (
    <Card
      title={t("laboratory.nearMisses")}
      subtitle={t("laboratory.nearMissesNote")}
      padded={false}
      actions={
        <Link href={NEAR_MISS_NOTE} className="text-xs text-accent hover:underline">
          {t("methodology.link")}
        </Link>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.obstacle")}</th>
              <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.observed")}</th>
              <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.required")}</th>
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.margin")}</th>
            </tr>
          </thead>
          <tbody>
            {misses.map((miss) => (
              <tr key={miss.hash} className="border-b hairline last:border-0">
                <td className="px-4 py-2.5 font-mono text-xs text-text">{miss.hash.slice(0, 12)}</td>
                <td className="px-4 py-2.5 text-text">{t(`laboratory.nearMiss.${miss.obstacle}` as MessageKey)}</td>
                <td className="px-4 py-2.5 text-right tabular text-text">{measured(miss, miss.observed, false)}</td>
                <td className="px-4 py-2.5 text-right tabular text-text-2">{asked(miss)}</td>
                <td className="px-4 py-2.5">
                  {miss.ratio === null ? (
                    <span className="text-xs text-text-2">{t("laboratory.nearMiss.noScale")}</span>
                  ) : (
                    <Badge tone={miss.grazing ? "warning" : "neutral"}>
                      {fill(t(miss.grazing ? "laboratory.nearMiss.grazing" : "laboratory.nearMiss.gap"), { ratio: fmt.percent(miss.ratio, 1) })}
                    </Badge>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/**
 * What the search tried, on CryptoWorld's three objectives (ADR-0059): the strategies none
 * other beats on all of them at once, with those the gate tested marked. It moves no verdict:
 * it is measured on the history searched, without deflating by the trials.
 */
function FrontierCard({ data }: { data: Laboratory }) {
  const { t, fmt } = useI18n();
  const rows = useMemo(() => frontierRows(data), [data]);
  const formats = useMemo(
    () => ({ drawdown: (value: number) => fmt.percent(value, 1), axis: (value: number) => fmt.percent(value, 0), sharpe: (value: number) => fmt.number(value, 2) }),
    [fmt],
  );
  if (rows.length === 0) return null;
  const gated = rows.filter((row) => row.gated).length;
  return (
    <Card
      title={t("laboratory.frontier")}
      subtitle={t("laboratory.frontierNote")}
      actions={
        <Link href={FRONTIER_NOTE} className="text-xs text-accent hover:underline">
          {t("methodology.link")}
        </Link>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
          <Stat
            label={t("laboratory.frontier.count")}
            value={fmt.number(rows.length, 0)}
            detail={fill(t("laboratory.frontier.countDetail"), { tried: fmt.number(data.tried, 0), gated: fmt.number(gated, 0) })}
          />
        </div>
        <ParetoChart
          points={rows.map((row) => ({ name: row.hash.slice(0, 12), drawdown: row.drawdown, sharpe: row.sharpe, gap: row.gap, gated: row.gated }))}
          names={{
            frontier: t("laboratory.frontier.strategies"),
            gated: t("laboratory.frontier.gated"),
            drawdown: t("laboratory.frontier.drawdown"),
            sharpe: t("laboratory.frontier.sharpe"),
            gap: t("laboratory.frontier.gap"),
          }}
          formats={formats}
          label={t("laboratory.frontier.chart")}
        />
        <div className="-mx-4 -mb-4 overflow-x-auto border-t hairline">
          <table className="w-full min-w-[640px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.frontier.sharpe")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.frontier.drawdown")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.frontier.gap")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.fitness")}</th>
                <th className="px-4 py-2.5 font-medium">{t("laboratory.col.gate")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.hash} className="border-b hairline last:border-0">
                  <td className="px-4 py-2.5 font-mono text-xs text-text">{row.hash.slice(0, 12)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{formats.sharpe(row.sharpe)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{formats.drawdown(row.drawdown)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{formats.sharpe(row.gap)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(row.fitness, 2)}</td>
                  <td className="px-4 py-2.5">
                    {row.gated ? <Badge tone="neutral">{t("laboratory.frontier.inGate")}</Badge> : <span className="text-text-2">—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Card>
  );
}

/**
 * The book of a search (ADR-0079): its robust strategies with different sources of return,
 * the variants set aside, and the members held together on the holdout, in equal parts and by
 * hierarchical risk parity, against each one alone.
 */
function BookCard({ data }: { data: Laboratory }) {
  const { t, fmt } = useI18n();
  const view = useMemo(() => bookView(data), [data]);
  if (!view) return null;
  const percent = (value: number | null) => (value == null ? "—" : fmt.percent(value, 1));
  const ratio = (value: number | null) => (value == null ? "—" : fmt.number(value, 2));
  const level = fmt.percent(view.confidence, 0);
  const interval = (line: BookLine) => {
    const { low, high } = line.significance;
    return low == null || high == null ? "—" : `${fmt.number(low, 2)} – ${fmt.number(high, 2)}`;
  };
  const held = (kind: "equal" | "hrp") => view.lines.find((line) => line.kind === kind);
  const name = (line: BookLine) => (line.kind === "member" ? (line.hash ?? "").slice(0, 12) : t(`laboratory.book.${line.kind}`));
  const portfolios = (["hrp", "equal"] as const).flatMap((kind) => {
    const line = held(kind);
    return line ? [{ kind, line }] : [];
  });
  const sourcesDetail = [
    fill(t("laboratory.book.sourcesDetail"), { variants: fmt.number(view.variants.length, 0), threshold: fmt.number(view.threshold, 1) }),
    view.unmeasured > 0 ? fill(t("laboratory.book.unmeasured"), { n: fmt.number(view.unmeasured, 0) }) : null,
  ].filter(Boolean).join(" · ");
  const bars = fmt.number(view.bars, 0);
  const single = view.members.length === 1;
  const header = "px-4 py-2.5 text-right font-medium";
  const noted = "underline decoration-dotted underline-offset-2 hover:text-accent";
  return (
    <Card
      title={t("laboratory.book")}
      subtitle={t("laboratory.bookNote")}
      actions={
        <Link href={BOOK_NOTE} className="text-xs text-accent hover:underline">
          {t("methodology.link")}
        </Link>
      }
    >
      {view.members.length === 0 ? (
        <p className="text-[13px] text-text-2">{t("laboratory.book.empty")}</p>
      ) : (
        <div className="flex flex-col gap-5">
          <div className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
            <Stat label={t("laboratory.book.sources")} value={fmt.number(view.members.length, 0)} detail={sourcesDetail} />
            {portfolios.map(({ kind, line }) => (
              <Stat
                key={kind}
                label={fill(t("laboratory.book.onHoldout"), { name: t(`laboratory.book.${kind}`) })}
                value={percent(line.totalReturn)}
                detail={fill(t("laboratory.book.statDetail"), { sharpe: ratio(line.significance.sharpe), level, interval: interval(line), drawdown: percent(line.drawdown) })}
              />
            ))}
          </div>
          <div className="flex flex-col gap-1.5 text-[13px] text-text-2">
            <p>{fill(t("laboratory.book.sample"), { bars, level })}</p>
            {view.undistinguished ? <p className="text-text">{fill(t("laboratory.book.undistinguished"), { bars })}</p> : null}
            {single ? <p>{t("laboratory.book.single")}</p> : null}
            {!single && !held("hrp") ? <p>{t("laboratory.book.noHrp")}</p> : null}
          </div>
          <div className="-mx-4 overflow-x-auto border-y hairline">
            <table className="w-full min-w-[680px] text-[13px]">
              <caption className="sr-only">{t("laboratory.book.holdout")}</caption>
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("laboratory.book.col.line")}</th>
                  <th className={header}>
                    <Link href={HOLDINGS_NOTE} className={noted}>
                      {t("laboratory.book.col.hrp")}
                    </Link>
                  </th>
                  <th className={header}>{t("laboratory.book.col.equal")}</th>
                  <th className={header}>{t("laboratory.book.col.return")}</th>
                  <th className={header}>
                    <Link href={SHARPE_INTERVAL_NOTE} className={noted}>
                      {fill(t("laboratory.book.col.sharpeInterval"), { level })}
                    </Link>
                  </th>
                  <th className={header}>
                    <Link href={PSR_NOTE} className={noted}>
                      {t("laboratory.book.col.psr")}
                    </Link>
                  </th>
                  <th className={header}>{t("laboratory.book.col.drawdown")}</th>
                </tr>
              </thead>
              <tbody>
                {view.lines.map((line) => (
                  <tr key={line.hash ?? line.kind} className="border-b hairline last:border-0">
                    <td className={line.kind === "member" ? "px-4 py-2.5 font-mono text-xs text-text" : "px-4 py-2.5 font-medium text-text"}>{name(line)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{percent(line.hrpWeight)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{percent(line.equalWeight)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{percent(line.totalReturn)}</td>
                    <td className="px-4 py-2.5 text-right tabular">
                      <span className="block text-text">{ratio(line.significance.sharpe)}</span>
                      <span className="block whitespace-nowrap text-xs text-text-2">{interval(line)}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{percent(line.significance.psr ?? null)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{percent(line.drawdown)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {portfolios.length > 0 ? (
            <div className="flex flex-col gap-2">
              <h3 className="text-xs font-medium text-text-2">{t("laboratory.book.concentration")}</h3>
              <div className="-mx-4 overflow-x-auto border-y hairline">
                <table className="w-full min-w-[420px] text-[13px]">
                  <thead className="text-left text-xs text-text-2">
                    <tr className="border-b hairline">
                      <th className="px-4 py-2.5 font-medium">{t("laboratory.book.col.portfolio")}</th>
                      <th className={header}>
                        <Link href={EFFECTIVE_NOTE} className={noted}>
                          {t("laboratory.book.col.bets")}
                        </Link>
                      </th>
                      <th className={header}>
                        <Link href={DIVERSIFICATION_NOTE} className={noted}>
                          {t("laboratory.book.col.diversification")}
                        </Link>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolios.map(({ kind, line }) => (
                      <tr key={kind} className="border-b hairline last:border-0">
                        <td className="px-4 py-2.5 font-medium text-text">{t(`laboratory.book.${kind}`)}</td>
                        <td className="px-4 py-2.5 text-right tabular text-text">{ratio(line.effectiveBets)}</td>
                        <td className="px-4 py-2.5 text-right tabular text-text">{ratio(line.diversification)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
          {view.variants.length > 0 ? (
            <div className="flex flex-col gap-2">
              <h3 className="text-xs font-medium text-text-2">{t("laboratory.book.variants")}</h3>
              <div className="-mx-4 overflow-x-auto border-y hairline">
                <table className="w-full min-w-[420px] text-[13px]">
                  <thead className="text-left text-xs text-text-2">
                    <tr className="border-b hairline">
                      <th className="px-4 py-2.5 font-medium">{t("laboratory.book.col.variant")}</th>
                      <th className="px-4 py-2.5 font-medium">{t("laboratory.book.col.of")}</th>
                      <th className={header}>{t("laboratory.book.col.correlation")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {view.variants.map((variant) => (
                      <tr key={variant.hash} className="border-b hairline last:border-0">
                        <td className="px-4 py-2.5 font-mono text-xs text-text">{variant.hash.slice(0, 12)}</td>
                        <td className="px-4 py-2.5 font-mono text-xs text-text-2">{variant.of.slice(0, 12)}</td>
                        <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(variant.correlation, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
          {view.correlation ? (
            <CorrelationHeatmap labels={view.correlation.labels} values={view.correlation.values} label={t("laboratory.book.correlation")} />
          ) : null}
        </div>
      )}
    </Card>
  );
}

/**
 * Each candidate of the gate against its null (ADR-0053): the best Sharpe ratio of everything
 * the gate sampled on each shuffle of the history, with the candidate's own marked. One at a
 * time, the first the gate tested by default.
 */
function NullCard({ data }: { data: Laboratory }) {
  const { t } = useI18n();
  const tested = useMemo(() => data.gated.filter((gated) => gated.permutation), [data.gated]);
  const [picked, setPicked] = useState<string | null>(null);
  const shown = tested.find((gated) => gated.definition_hash === picked) ?? tested[0];
  if (!shown?.permutation) return null;
  return (
    <Card
      title={t("null.title")}
      subtitle={t("null.noteSearch")}
      actions={
        <Link href={noteHref("permutation_null")} className="text-xs text-accent hover:underline">
          {t("methodology.link")}
        </Link>
      }
    >
      <div className="flex flex-col gap-4">
        {tested.length > 1 ? (
          <div className="max-w-xs">
            <Field label={t("null.candidate")} htmlFor="null-candidate">
              <Select id="null-candidate" value={shown.definition_hash} onChange={(event) => setPicked(event.target.value)}>
                {tested.map((gated) => (
                  <option key={gated.definition_hash} value={gated.definition_hash}>
                    {`${gated.definition_hash.slice(0, 12)} · ${t(`laboratory.standing.${gated.standing}` as MessageKey)}`}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        ) : null}
        <NullDistribution permutation={shown.permutation} />
      </div>
    </Card>
  );
}

/**
 * The luck of a search (ADR-0053): the best Sharpe ratio its trials would show without edge,
 * by how many there were, and each candidate at the N it was judged by.
 */
function LuckCard({ data }: { data: Laboratory }) {
  const { t, fmt } = useI18n();
  const luck = data.luck;
  const candidates = useMemo(() => luckCandidates(data.gated), [data.gated]);
  if (!luck) return null;
  const sharpe = (value: number) => fmt.number(value, 3);
  const trials = searchTrials(data);
  const detail = trials.prior > 0
    ? fill(t("laboratory.luck.expectedPrior"), { trials: fmt.number(trials.deflatedBy, 0), alone: sharpe(luck.alone) })
    : fill(t("laboratory.luck.expectedAlone"), { trials: fmt.number(trials.deflatedBy, 0) });
  return (
    <Card
      title={t("laboratory.luck")}
      subtitle={t("laboratory.luckNote")}
      actions={
        <Link href={LUCK_NOTE} className="text-xs text-accent hover:underline">
          {t("methodology.link")}
        </Link>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
          <Stat label={t("laboratory.luck.expected")} value={sharpe(luck.expected)} detail={detail} />
          <Stat label={t("laboratory.luck.variance")} value={fmt.number(luck.variance, 4)} detail={fill(t("laboratory.luck.sampled"), { sampled: fmt.number(luck.sampled, 0) })} />
        </div>
        <LuckChart
          curve={luck.curve}
          candidates={candidates.map((found) => ({ name: found.hash, trials: found.trials, sharpe: found.sharpe }))}
          alone={trials.prior > 0 ? trials.tried : null}
          names={{
            curve: t("laboratory.luck.curve"),
            candidates: t("laboratory.candidates.short"),
            trials: t("laboratory.luck.trials"),
            sharpe: t("laboratory.luck.sharpe"),
            alone: t("laboratory.luck.alone"),
          }}
          format={sharpe}
          label={t("laboratory.luck.chart")}
        />
      </div>
    </Card>
  );
}

/**
 * A search of the Laboratory (ADR-0060) as a background job: how many strategies it tried,
 * and where each candidate of its gate stands on the holdout it never saw.
 */
export function LaboratoryResult({ data }: { data: Laboratory }) {
  const { t, fmt } = useI18n();
  const subtitle = `${data.symbol} · ${fmt.date(String(data.start))} – ${fmt.date(String(data.end))}`;
  const trials = searchTrials(data);
  const deflation = trials.prior > 0
    ? fill(t("laboratory.deflatedBy.prior"), { tried: fmt.number(trials.tried, 0), prior: fmt.number(trials.prior, 0) })
    : t("laboratory.deflatedBy.alone");
  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("laboratory.title")}
        subtitle={subtitle}
        actions={
          <Link href={noteHref("laboratory_trials")} className="text-xs text-accent hover:underline">
            {t("methodology.link")}
          </Link>
        }
      >
        <StatGrid>
          <Stat label={t("laboratory.deflatedBy")} value={fmt.number(trials.deflatedBy, 0)} detail={deflation} />
          <Stat label={t("laboratory.tried")} value={fmt.number(data.tried, 0)} detail={fill(t("laboratory.refused"), { refused: fmt.number(data.refused, 0) })} />
          <Stat label={t("laboratory.sampled")} value={fmt.number(data.sampled, 0)} />
          <Stat label={t("laboratory.gated")} value={fmt.number(data.gated.length, 0)} />
          <Stat label={t("laboratory.holdoutFrom")} value={fmt.date(String(data.holdout_start))} />
        </StatGrid>
      </Card>

      <LuckCard data={data} />

      <FrontierCard data={data} />

      <NearMissesCard data={data} />

      <NullCard data={data} />

      <BookCard data={data} />

      <Card title={t("laboratory.candidates")} padded={false}>
        {data.gated.length === 0 ? (
          <p className="px-4 py-3 text-[13px] text-text-2">{t("laboratory.none")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Link href={noteHref("laboratory_fitness")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
                      {t("laboratory.col.fitness")}
                    </Link>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Link href={noteHref("deflated_sharpe")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
                      {t("laboratory.col.sharpe")}
                    </Link>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Link href={LUCK_NOTE} className="underline decoration-dotted underline-offset-2 hover:text-accent">
                      {t("laboratory.col.bar")}
                    </Link>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Link href={noteHref("laboratory_holdout")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
                      {t("laboratory.col.holdout")}
                    </Link>
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.trades")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("laboratory.col.standing")}</th>
                </tr>
              </thead>
              <tbody>
                {data.gated.map((gated) => (
                  <tr key={gated.definition_hash} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 font-mono text-xs text-text">{gated.definition_hash.slice(0, 12)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(gated.fitness ?? null, 2)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(gated.deflated?.sharpe ?? null, 3)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(gated.deflated?.threshold ?? null, 3)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(gated.holdout.total_return, 1)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(gated.holdout.trades, 0)}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={TONE[gated.standing]}>{t(`laboratory.standing.${gated.standing}` as MessageKey)}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
