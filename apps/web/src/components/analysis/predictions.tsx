"use client";

import { useMemo } from "react";

import { Explained } from "@/components/analysis/direction";
import { TimeSeriesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card, Stat, StatGrid } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { isDecided } from "@/lib/util/direction";
import { driftTone, followVerdict, frequencyKey, outcomeTone, scoringTone, skillVerdict, windowLines, type LiveHits, type PredictionCall, type TrackRecord } from "@/lib/util/predictions";

/** A bar's label as the series gives it: a session date, or an instant intraday. */
function useBarLabel() {
  const { fmt } = useI18n();
  return (bar: string) => (bar.includes("T") ? fmt.dateTime(bar) : fmt.date(bar));
}

/**
 * What the owner's live calls are worth (ADR-0070): the hits of the calls that do not overlap
 * against what each promised, the coverage of their conformal sets and whether the model
 * drifted, with what is still waiting for its bar.
 */
export function TrackRecordView({ data }: { data: TrackRecord }) {
  const { t, fmt } = useI18n();
  const hits = data.hits;
  const coverage = data.coverage;
  const percent = (value: number | null | undefined) => fmt.percent(value ?? null, 1);
  const counts = fill(t("predictions.counts"), {
    pending: fmt.number(data.pending, 0),
    resolved: fmt.number(data.resolved, 0),
    gaps: fmt.number(data.gaps, 0),
    lost: fmt.number(data.lost, 0),
  });
  const drift = fill(t(`predictions.drift.${data.drift}.detail` as MessageKey), {
    min: fmt.number(data.min_calls, 0),
    watch: percent(data.watch_level),
    drift: percent(data.drift_level),
  });

  return (
    <Card title={t("predictions.record")} subtitle={data.symbol ?? t("predictions.allSymbols")}>
      <StatGrid>
        <Stat label={t("predictions.calls")} value={fmt.number(data.recorded, 0)} detail={counts} />
        <Stat
          label={t("predictions.liveHitRate")}
          value={percent(hits?.rate)}
          detail={hits ? fill(t("predictions.ci"), { low: percent(hits.low), high: percent(hits.high), calls: fmt.number(hits.calls, 0) }) : t("predictions.noneResolved")}
        />
        <Stat
          label={t("predictions.promised")}
          value={percent(hits?.promised)}
          detail={hits ? fill(t("predictions.gap"), { gap: fmt.signedPercent(hits.gap, 1), p: fmt.number(hits.p_value, 3) }) : undefined}
        />
        <Stat
          label={t("predictions.coverage")}
          value={percent(coverage?.rate)}
          detail={coverage ? fill(t("predictions.coverageDetail"), { promised: percent(coverage.promised), p: fmt.number(coverage.p_value, 3) }) : t("predictions.noSets")}
        />
        <Stat
          label={t("predictions.decided")}
          value={fmt.number(data.decided, 0)}
          detail={fill(t("predictions.abstained"), { abstained: fmt.number(data.abstained, 0), revised: fmt.number(data.revised, 0) })}
        />
      </StatGrid>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Badge tone={driftTone(data.drift)}>{t(`predictions.drift.${data.drift}` as MessageKey)}</Badge>
        {data.undercovers ? <Badge tone="warning">{t("predictions.undercovers")}</Badge> : null}
      </div>
      <p className="mt-3 text-[13px] leading-relaxed text-text-2">
        {drift}{" "}
        <Explained note="live_hit_rate">{t("predictions.how")}</Explained>
      </p>
    </Card>
  );
}

/**
 * What the live probabilities are worth beyond the hit rate (ADR-0093): their Brier score
 * against the base rate each market had shown, whether that skill is beyond chance, and what
 * following the decided calls returned before costs, with the cost at which it stops paying.
 */
export function LiveScoring({ data }: { data: TrackRecord }) {
  const { t, fmt } = useI18n();
  const { skill, followed } = data;
  const skilled = skillVerdict(skill);
  const follows = followVerdict(followed);
  const p = (value: number | null | undefined) => fmt.number(value ?? null, 3);

  return (
    <Card title={t("predictions.scoring")} subtitle={t("predictions.scoringNote")}>
      <StatGrid>
        <Stat
          label={t("predictions.brier")}
          value={fmt.number(skill?.brier ?? null, 3)}
          detail={skill ? fill(t("predictions.brierDetail"), { reference: fmt.number(skill.reference, 3), calls: fmt.number(skill.calls, 0) }) : t("predictions.noneResolved")}
        />
        <Stat
          label={t("predictions.skill")}
          value={fmt.signedPercent(skill?.skill ?? null, 1)}
          detail={skill ? fill(t("predictions.skillDetail"), { p: p(skill.p_value) }) : undefined}
        />
        <Stat
          label={t("predictions.followed")}
          value={fmt.signedPercent(followed?.followed ?? null, 2)}
          detail={followed ? fill(t("predictions.followedDetail"), { held: fmt.signedPercent(followed.held, 2), p: p(followed.excess_p_value), calls: fmt.number(followed.calls, 0) }) : t("predictions.noneDecided")}
        />
        <Stat
          label={t("predictions.breakEven")}
          value={followed?.break_even != null ? fill(t("predictions.bps"), { bps: fmt.number(followed.break_even * 10_000, 1) }) : "—"}
          detail={followed ? t("predictions.breakEvenDetail") : undefined}
        />
      </StatGrid>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Badge tone={scoringTone(skilled)}>{t(`predictions.skill.${skilled}` as MessageKey)}</Badge>
        <Badge tone={scoringTone(follows)}>{t(`predictions.follow.${follows}` as MessageKey)}</Badge>
      </div>
      <p className="mt-3 text-[13px] leading-relaxed text-text-2">
        {t("predictions.scoringExplain")} <Explained note="live_skill">{t("predictions.howSkill")}</Explained>
        {" · "}
        <Explained note="live_follow">{t("predictions.howFollow")}</Explained>
      </p>
    </Card>
  );
}

/** Each band of the probability of a rise against how often the bar rose, with its interval. */
export function Reliability({ data }: { data: TrackRecord }) {
  const { t, fmt } = useI18n();
  if (data.reliability.length === 0) return null;
  const percent = (value: number) => fmt.percent(value, 1);
  return (
    <Card title={t("predictions.reliability")} subtitle={t("predictions.reliabilityNote")} padded={false}>
      <div className="@container overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">
                <Explained note="live_reliability">{t("predictions.col.band")}</Explained>
              </th>
              <th className="px-4 py-2.5 text-right font-medium">{t("predictions.col.calls")}</th>
              <th className="px-4 py-2.5 text-right font-medium">{t("predictions.col.meanProbability")}</th>
              <th className="px-4 py-2.5 text-right font-medium">{t("predictions.col.rose")}</th>
              <th className="hidden px-4 py-2.5 text-right font-medium @xl:table-cell">{t("predictions.col.interval")}</th>
            </tr>
          </thead>
          <tbody>
            {data.reliability.map((band) => {
              const interval = `${percent(band.frequency_low)} – ${percent(band.frequency_high)}`;
              return (
                <tr key={band.low} className="border-b hairline last:border-0">
                  <td className="px-4 py-2.5 align-top tabular text-text">{`${percent(band.low)} – ${percent(band.high)}`}</td>
                  <td className="px-4 py-2.5 text-right align-top tabular text-text">{fmt.number(band.calls, 0)}</td>
                  <td className="px-4 py-2.5 text-right align-top tabular text-text-2">{percent(band.mean_probability)}</td>
                  <td className="px-4 py-2.5 text-right align-top tabular text-text">
                    {percent(band.frequency)}
                    <span className="block text-xs text-muted @xl:hidden">{interval}</span>
                  </td>
                  <td className="hidden px-4 py-2.5 text-right align-top tabular text-text-2 @xl:table-cell">{interval}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** The hits of each stretch of consecutive calls against what they promised, drawn and listed. */
export function HitsOverTime({ data }: { data: TrackRecord }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const lines = useMemo(() => {
    const found = windowLines(data);
    return [
      { name: t("predictions.liveHitRate"), color: seriesColor(tokens, 0), points: found.hits },
      { name: t("predictions.promised"), color: seriesColor(tokens, 1), points: found.promised },
    ];
  }, [data, t, tokens]);
  const percent = (value: number) => fmt.percent(value, 1);

  return (
    <Card title={t("predictions.overTime")} subtitle={t("predictions.overTimeNote")} padded={false}>
      {data.windows.length === 0 ? (
        <p className="px-4 py-3 text-[13px] text-text-2">{t("predictions.noneResolved")}</p>
      ) : (
        <>
          <div className="px-4 pt-4">
            <TimeSeriesChart lines={lines} format={percent} label={t("predictions.overTime")} height={240} />
          </div>
          <div className="@container overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("predictions.col.stretch")}</th>
                  <HitHeads explained />
                </tr>
              </thead>
              <tbody>
                {data.windows.map((window) => (
                  <tr key={`${window.first}-${window.last}`} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 align-top tabular text-text">{`${fmt.date(window.first)} – ${fmt.date(window.last)}`}</td>
                    <HitCells hits={window.hits} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

/** The headers of `HitCells`: interval and p-value get their own column once the card is wide. */
function HitHeads({ explained = false }: { explained?: boolean }) {
  const { t } = useI18n();
  const rate = t("predictions.liveHitRate");
  return (
    <>
      <th className="px-4 py-2.5 text-right font-medium">{t("predictions.col.calls")}</th>
      <th className="px-4 py-2.5 text-right font-medium">{explained ? <Explained note="live_hit_rate">{rate}</Explained> : rate}</th>
      <th className="hidden px-4 py-2.5 text-right font-medium @xl:table-cell">{t("predictions.col.interval")}</th>
      <th className="px-4 py-2.5 text-right font-medium">{t("predictions.promised")}</th>
      <th className="hidden px-4 py-2.5 text-right font-medium @xl:table-cell">{t("predictions.col.p")}</th>
    </>
  );
}

/**
 * Calls, hit rate, interval, promise and p-value of a group of calls, as table cells. In a
 * narrow card the interval goes under the hit rate and the p-value under the promise: two more
 * columns would squeeze the rest.
 */
function HitCells({ hits }: { hits: LiveHits }) {
  const { t, fmt } = useI18n();
  const percent = (value: number) => fmt.percent(value, 1);
  const interval = `${percent(hits.low)} – ${percent(hits.high)}`;
  const p = fmt.number(hits.p_value, 3);
  return (
    <>
      <td className="px-4 py-2.5 text-right align-top tabular text-text">{fmt.number(hits.calls, 0)}</td>
      <td className="px-4 py-2.5 text-right align-top tabular text-text">
        {percent(hits.rate)}
        <span className="block text-xs text-muted @xl:hidden">{interval}</span>
      </td>
      <td className="hidden px-4 py-2.5 text-right align-top tabular text-text-2 @xl:table-cell">{interval}</td>
      <td className="px-4 py-2.5 text-right align-top tabular text-text-2">
        {percent(hits.promised)}
        <span className="block text-xs text-muted @xl:hidden">{fill(t("predictions.pShort"), { p })}</span>
      </td>
      <td className="hidden px-4 py-2.5 text-right align-top tabular text-text-2 @xl:table-cell">{p}</td>
    </>
  );
}

/** The live hits by the verdict the model had when it called, and by symbol. */
export function HitsByGroup({ data }: { data: TrackRecord }) {
  const { t } = useI18n();
  const groups = [
    ...data.by_verdict.map((group) => ({ key: `verdict-${group.verdict}`, name: t(`predictions.verdict.${group.verdict}` as MessageKey), hits: group.hits })),
    ...data.by_symbol.map((group) => ({ key: `symbol-${group.symbol}`, name: group.symbol, hits: group.hits })),
  ];
  if (groups.length === 0) return null;
  return (
    <Card title={t("predictions.byGroup")} subtitle={t("predictions.byGroupNote")} padded={false}>
      <div className="@container overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="px-4 py-2.5 font-medium">{t("predictions.col.group")}</th>
              <HitHeads />
            </tr>
          </thead>
          <tbody>
            {groups.map((group) => (
              <tr key={group.key} className="border-b hairline last:border-0">
                <td className="px-4 py-2.5 align-top text-text">{group.name}</td>
                <HitCells hits={group.hits} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/**
 * The latest calls as they were made, with their outcome once their bar closed. The table
 * follows the card's width: in a narrow one the bar goes under the symbol, the probability under
 * the call and the change and the hit under the outcome; the due time and the promise get a
 * column only where there is room for them.
 */
export function CallsTable({ calls, total }: { calls: PredictionCall[]; total: number }) {
  const { t, fmt } = useI18n();
  const barLabel = useBarLabel();
  const subtitle = fill(t("predictions.historyNote"), { shown: fmt.number(calls.length, 0), total: fmt.number(total, 0) });
  const head = "px-3 py-2.5 font-medium first:pl-4 last:pr-4";
  const cell = "px-3 py-2.5 align-top first:pl-4 last:pr-4";
  return (
    <Card title={t("predictions.history")} subtitle={subtitle} padded={false}>
      {calls.length === 0 ? (
        <p className="px-4 py-3 text-[13px] text-text-2">{t("predictions.empty")}</p>
      ) : (
        <div className="@container overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className={head}>{t("predictions.col.symbol")}</th>
                <th className={`hidden ${head} @2xl:table-cell`}>{t("predictions.col.bar")}</th>
                <th className={head}>{t("predictions.col.call")}</th>
                <th className={`hidden ${head} text-right @2xl:table-cell`}>
                  <Explained note="direction_calibration">{t("predictions.col.probability")}</Explained>
                </th>
                <th className={`hidden ${head} text-right @4xl:table-cell`}>
                  <Explained note="direction_hit_rate">{t("predictions.promised")}</Explained>
                </th>
                <th className={`hidden ${head} @3xl:table-cell`}>{t("predictions.col.due")}</th>
                <th className={head}>{t("predictions.col.outcome")}</th>
                <th className={`hidden ${head} text-right @2xl:table-cell`}>{t("predictions.col.change")}</th>
                <th className={`hidden ${head} @2xl:table-cell`}>{t("predictions.col.hit")}</th>
              </tr>
            </thead>
            <tbody>
              {calls.map((call) => {
                const outcome = call.outcome;
                const hit = outcome.hit === true ? "predictions.hit.yes" : outcome.hit === false ? "predictions.hit.no" : isDecided(call.call) ? "predictions.hit.pending" : "predictions.hit.abstained";
                const bars = frequencyKey(call.frequency);
                const bar = (
                  <>
                    <span className="whitespace-nowrap">{barLabel(String(call.bar))}</span>
                    <span className="block whitespace-nowrap text-xs text-muted">{fill(t("predictions.ahead"), { horizon: fmt.number(call.horizon, 0), frequency: bars ? t(bars) : call.frequency })}</span>
                  </>
                );
                const probability = fmt.percent(call.probability, 1);
                const change = fmt.signedPercent(outcome.change ?? null, 2);
                return (
                  <tr key={call.id} className="border-b hairline last:border-0">
                    <td className={`${cell} text-text`}>
                      <span className="font-mono">{call.symbol}</span>
                      <span className="block tabular text-xs text-text-2 @2xl:hidden">{bar}</span>
                    </td>
                    <td className={`hidden ${cell} tabular text-text @2xl:table-cell`}>{bar}</td>
                    <td className={`${cell} text-text`}>
                      {t(`direction.call.${call.call}` as MessageKey)}
                      <span className="block tabular text-xs text-muted @2xl:hidden">{probability}</span>
                    </td>
                    <td className={`hidden ${cell} text-right tabular text-text @2xl:table-cell`}>{probability}</td>
                    <td className={`hidden ${cell} text-right tabular text-text-2 @4xl:table-cell`}>{fmt.percent(call.promised, 1)}</td>
                    <td className={`hidden ${cell} whitespace-nowrap tabular text-text-2 @3xl:table-cell`}>{fmt.dateTime(call.due)}</td>
                    <td className={cell}>
                      <Badge tone={outcomeTone(outcome.status)} icon={false}>
                        {t(`predictions.outcome.${outcome.status}` as MessageKey)}
                      </Badge>
                      <span className="mt-1 block tabular text-xs text-text-2 @2xl:hidden">{`${change} · ${t(hit as MessageKey)}`}</span>
                    </td>
                    <td className={`hidden ${cell} text-right tabular text-text @2xl:table-cell`}>{change}</td>
                    <td className={`hidden ${cell} text-text @2xl:table-cell`}>{t(hit as MessageKey)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
