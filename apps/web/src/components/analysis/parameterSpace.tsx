"use client";

import Link from "next/link";

import { Explained } from "@/components/analysis/direction";
import { HistogramChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { noteHref } from "@/lib/util/methodology";
import { axisParts, axisValue, sharpeBins, SPACE_NOTES, spaceTone, spaceVerdict, type ParameterAxis, type ParameterSpace } from "@/lib/util/parameterSpace";

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{note ? <Explained note={note}>{label}</Explained> : label}</dt>
      <dd className="tabular text-text">{value}</dd>
    </div>
  );
}

/**
 * A strategy's whole parameter space, backtested (SPP, ADR-0064): the median Sharpe ratio,
 * which nobody picked for being good, against the best and the strategy's own; every
 * combination drawn as a histogram with those three marked, and each number that moves with
 * its range, its own value and its value in the best. It informs; it does not filter.
 */
export function ParameterSpaceResult({ data, symbol }: { data: ParameterSpace; symbol?: string }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const verdict = spaceVerdict(data);
  const spread = data.spread;
  const sharpe = (value: number | null | undefined) => fmt.number(value ?? null, 2);
  const percent = (value: number | null | undefined) => fmt.percent(value ?? null, 0);
  const tried = data.combos.length + data.refused;
  const bins = sharpeBins(data.combos.map((combo) => combo.sharpe ?? null));
  const measuredOwn = data.observed !== null && data.observed !== undefined;

  const explanation =
    verdict === "positive" || verdict === "negative"
      ? fill(t(`space.explain.${verdict}` as MessageKey), {
          count: fmt.number(data.combos.length - data.untraded, 0),
          median: sharpe(spread?.median),
          best: sharpe(spread?.best),
          gap: sharpe(spread?.gap),
        })
      : t(`space.explain.${verdict}` as MessageKey);
  const own = measuredOwn ? fill(t("space.own"), { observed: sharpe(data.observed), percentile: percent(data.observed_percentile), gap: sharpe(data.observed_gap) }) : t("space.ownUnmeasured");
  const sample = data.truncated ? fill(t("space.sample"), { tried: fmt.number(tried, 0), size: fmt.number(data.size, 0) }) : fill(t("space.whole"), { size: fmt.number(data.size, 0) });

  const name = (axis: ParameterAxis) => {
    const parts = axisParts(axis.name);
    const where = parts.block ? t(`space.block.${parts.block}` as MessageKey) : null;
    const condition = parts.position ? fill(t("space.condition"), { position: String(parts.position) }) : null;
    const leg = parts.leg ? t(`space.leg.${parts.leg}` as MessageKey) : null;
    return { where: [where, condition, leg].filter(Boolean).join(" · "), what: parts.rest };
  };
  const number = (value: number | null | undefined, integer: boolean) => axisValue(value, integer, fmt.number);

  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("space.title")}
        subtitle={[symbol, data.definition_hash].filter(Boolean).join(" · ")}
        actions={
          <Link href={noteHref(SPACE_NOTES.space)} className="text-xs text-accent hover:underline">
            {t("space.how")}
          </Link>
        }
      >
        <div className="flex flex-col gap-3">
          <div>
            <Badge tone={spaceTone(data)}>{t(`space.verdict.${verdict}` as MessageKey)}</Badge>
          </div>
          <p className="text-[13px] leading-relaxed text-text">{explanation}</p>
          {verdict === "empty" ? null : (
            <>
              <p className="text-[13px] leading-relaxed text-text-2">{own}</p>
              <p className="text-xs leading-relaxed text-muted">
                {sample} {t("space.informs")}
              </p>
            </>
          )}
        </div>
      </Card>

      {verdict === "empty" ? null : (
        <div className="grid grid-cols-1 gap-6 2xl:grid-cols-[minmax(0,3fr)_minmax(320px,2fr)]">
          <Card title={t("space.histogram")} subtitle={t("space.histogramNote")}>
            {bins.length === 0 ? (
              <p className="text-[13px] text-text-2">{t("space.explain.unmeasured")}</p>
            ) : (
              <HistogramChart
                label={t("space.histogram")}
                bins={bins}
                format={(value) => fmt.number(value, 2)}
                markers={[
                  ...(spread ? [{ value: spread.median, name: t("space.marker.median"), color: tokens.text2 }] : []),
                  ...(measuredOwn ? [{ value: data.observed as number, name: t("space.marker.own"), color: tokens.series[1] ?? tokens.text }] : []),
                  ...(spread ? [{ value: spread.best, name: t("space.marker.best"), color: tokens.series[2] ?? tokens.text }] : []),
                ]}
              />
            )}
          </Card>
          <Card title={t("space.figures")} padded={false}>
            <section className="px-4 py-3">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px]">
                <Figure label={t("space.fig.median")} value={sharpe(spread?.median)} note={SPACE_NOTES.space} />
                <Figure label={t("space.fig.p25")} value={sharpe(spread?.p25)} />
                <Figure label={t("space.fig.p5")} value={sharpe(spread?.p5)} />
                <Figure label={t("space.fig.positive")} value={percent(spread?.positive_share)} />
                <Figure label={t("space.fig.best")} value={sharpe(spread?.best)} />
                <Figure label={t("space.fig.gap")} value={sharpe(spread?.gap)} note={SPACE_NOTES.gap} />
                <Figure label={t("space.fig.optimism")} value={percent(spread?.optimism)} note={SPACE_NOTES.gap} />
                <Figure label={t("space.fig.observed")} value={sharpe(data.observed)} />
                <Figure label={t("space.fig.observedGap")} value={sharpe(data.observed_gap)} note={SPACE_NOTES.gap} />
                <Figure label={t("space.fig.percentile")} value={percent(data.observed_percentile)} />
              </dl>
            </section>
            <section className="border-t hairline px-4 py-3">
              <dl className="grid grid-cols-3 gap-x-6 gap-y-3 text-[13px]">
                <Figure label={t("space.fig.tried")} value={`${fmt.number(tried, 0)} / ${fmt.number(data.size, 0)}`} />
                <Figure label={t("space.fig.refused")} value={fmt.number(data.refused, 0)} />
                <Figure label={t("space.fig.untraded")} value={fmt.number(data.untraded, 0)} />
              </dl>
            </section>
          </Card>
        </div>
      )}

      {data.axes.length === 0 ? null : (
        <Card title={t("space.axes")} subtitle={t("space.axesNote")} padded={false}>
          <div className="@container overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-3 py-2.5 font-medium first:pl-4">{t("space.col.number")}</th>
                  <th className="hidden px-3 py-2.5 font-medium @xl:table-cell">{t("space.col.range")}</th>
                  <th className="px-3 py-2.5 text-right font-medium">{t("space.col.own")}</th>
                  <th className="hidden px-3 py-2.5 font-medium @2xl:table-cell">{t("space.col.values")}</th>
                  <th className="px-3 py-2.5 text-right font-medium last:pr-4">{t("space.col.best")}</th>
                </tr>
              </thead>
              <tbody>
                {data.axes.map((axis) => {
                  const label = name(axis);
                  const range = `${number(axis.low, axis.integer)} – ${number(axis.high, axis.integer)}`;
                  return (
                    <tr key={axis.name} className="border-b hairline last:border-0">
                      <td className="px-3 py-2.5 align-top first:pl-4">
                        <div className="text-text">{label.what}</div>
                        {label.where ? <div className="text-xs text-muted">{label.where}</div> : null}
                        <div className="text-xs text-muted @xl:hidden">{range}</div>
                      </td>
                      <td className="hidden px-3 py-2.5 align-top tabular text-text-2 @xl:table-cell">{range}</td>
                      <td className="px-3 py-2.5 text-right align-top tabular text-text">{number(axis.value, axis.integer)}</td>
                      <td className="hidden px-3 py-2.5 align-top tabular text-text-2 @2xl:table-cell">{axis.values.map((value) => number(value, axis.integer)).join(" · ")}</td>
                      <td className="px-3 py-2.5 text-right align-top tabular text-text last:pr-4">{number(axis.best, axis.integer)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
