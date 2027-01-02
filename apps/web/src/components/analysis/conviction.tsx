"use client";

import Link from "next/link";

import { Explained } from "@/components/analysis/direction";
import { HistogramChart, TimeSeriesChart } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, Card } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { CONVICTION_NOTES, convictionTone, convictionVerdict, outcomes, sizeBins, sizeSummary, unlabelled, type Conviction } from "@/lib/util/conviction";
import { noteHref } from "@/lib/util/methodology";

function Figure({ label, value, note, detail }: { label: string; value: string; note?: string; detail?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{note ? <Explained note={note}>{label}</Explained> : label}</dt>
      <dd className="tabular text-text">{value}</dd>
      {detail ? <dd className="text-xs text-muted">{detail}</dd> : null}
    </div>
  );
}

/**
 * A strategy sized by its meta-model's conviction (ADR-0065, ADR-0066): what the triple
 * barrier said of each signal, how the meta-model did on the trades it did not see and, if it
 * beat taking every signal beyond luck, the strategy with and without the conviction from the
 * first bar it did not train on. Without a usable meta-model, why nothing was sized.
 */
export function ConvictionResult({ data, symbol }: { data: Conviction; symbol?: string }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const verdict = convictionVerdict(data);
  const { labels, model, flat, sized } = data;
  const evaluation = model?.evaluation ?? null;
  const sharpe = (value: number | null | undefined) => fmt.number(value ?? null, 2);
  const percent = (value: number | null | undefined, digits = 0) => fmt.percent(value ?? null, digits);
  const start = flat ? fmt.date(flat.start) : "—";
  const counts = { taken: fmt.number(data.taken, 0), count: fmt.number(data.sizes.length, 0) };

  const explanation =
    verdict === "refused"
      ? fill(t(`conviction.refusal.${data.refusal ?? "no_edge"}` as MessageKey), { signals: fmt.number(data.signals, 0) })
      : fill(t(`conviction.explain.${verdict}` as MessageKey), { start, flat: sharpe(data.sharpe_flat), sized: sharpe(data.sharpe_sized), ...counts });
  const learned = evaluation && model ? fill(t("conviction.learned"), { train: fmt.number(model.train, 0), trades: fmt.number(evaluation.trades, 0) }) : null;
  const fractions = data.sizes.map((size) => size.fraction);
  const bins = sizeBins(fractions);
  const summary = sizeSummary(fractions);
  const money = (value: number) => fmt.money(value, flat?.currency ?? "EUR");

  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("conviction.title")}
        subtitle={[symbol, data.definition_hash].filter(Boolean).join(" · ")}
        actions={
          <Link href={noteHref(CONVICTION_NOTES.sizing)} className="text-xs text-accent hover:underline">
            {t("conviction.how")}
          </Link>
        }
      >
        <div className="flex flex-col gap-3">
          <div>
            <Badge tone={convictionTone(verdict)}>{t(`conviction.verdict.${verdict}` as MessageKey)}</Badge>
          </div>
          <p className="text-[13px] leading-relaxed text-text">{explanation}</p>
          {learned ? <p className="text-[13px] leading-relaxed text-text-2">{learned}</p> : null}
          <p className="text-xs leading-relaxed text-muted">{t("conviction.informs")}</p>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card
          title={t("conviction.labels")}
          subtitle={labels ? fill(t("conviction.barriers"), { profit: fmt.number(labels.profit_mult, 1), stop: fmt.number(labels.stop_mult, 1), horizon: fmt.number(labels.horizon, 0) }) : undefined}
        >
          {labels ? (
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3">
              <Figure label={t("conviction.fig.signals")} value={fmt.number(data.signals, 0)} />
              <Figure label={t("conviction.fig.labelled")} value={fmt.number(labels.labelled, 0)} note={CONVICTION_NOTES.barrier} />
              <Figure label={t("conviction.fig.unlabelled")} value={fmt.number(unlabelled(labels), 0)} />
              {outcomes(labels).map((outcome) => (
                <Figure key={outcome.key} label={t(`conviction.fig.${outcome.key}` as MessageKey)} value={fmt.number(outcome.count, 0)} detail={percent(outcome.share)} />
              ))}
              <Figure label={t("conviction.fig.right")} value={percent(labels.right)} note={CONVICTION_NOTES.barrier} />
              <Figure label={t("conviction.fig.hurdle")} value={percent(data.hurdle, 2)} />
              <Figure label={t("conviction.fig.held")} value={fmt.number(labels.held ?? null, 1)} />
            </dl>
          ) : (
            <p className="text-[13px] leading-relaxed text-text-2">{t("conviction.noLabels")}</p>
          )}
        </Card>

        <Card title={t("conviction.model")} subtitle={model?.features.length ? model.features.join(" · ") : undefined}>
          {!model ? (
            <p className="text-[13px] leading-relaxed text-text-2">{t("conviction.noModel")}</p>
          ) : model.refusal ? (
            <p className="text-[13px] leading-relaxed text-text-2">{t(`conviction.meta.${model.refusal}` as MessageKey)}</p>
          ) : evaluation ? (
            <div className="flex flex-col gap-3">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3">
                <Figure label={t("conviction.fig.events")} value={fmt.number(model.events, 0)} />
                <Figure label={t("conviction.fig.train")} value={fmt.number(model.train, 0)} />
                <Figure label={t("conviction.fig.trades")} value={fmt.number(evaluation.trades, 0)} note={CONVICTION_NOTES.meta} />
                <Figure label={t("conviction.fig.selected")} value={fmt.number(evaluation.selected, 0)} detail={percent(evaluation.taken_share)} />
                <Figure label={t("conviction.fig.accuracy")} value={percent(evaluation.accuracy, 1)} />
                <Figure label={t("conviction.fig.baseline")} value={percent(evaluation.baseline, 1)} />
                <Figure label={t("conviction.fig.precision")} value={percent(evaluation.precision, 1)} note={CONVICTION_NOTES.meta} />
                <Figure label={t("conviction.fig.edge")} value={percent(evaluation.edge, 1)} detail={fill(t("conviction.atLeast"), { value: percent(evaluation.min_edge, 0) })} />
                <Figure label={t("conviction.fig.pValue")} value={fmt.number(evaluation.p_value ?? null, 3)} detail={fill(t("conviction.atMost"), { value: fmt.number(evaluation.alpha, 2) })} />
              </dl>
              <div>
                <Badge tone={evaluation.usable ? "good" : "neutral"}>{t(evaluation.usable ? "conviction.usable" : "conviction.unusable")}</Badge>
              </div>
            </div>
          ) : null}
        </Card>
      </div>

      {flat && sized ? (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]">
          <Card title={t("conviction.equity")} subtitle={fill(t("conviction.since"), { start })}>
            <TimeSeriesChart
              label={t("conviction.equity")}
              format={money}
              reference={flat.initial_capital}
              lines={[
                { name: t("conviction.flat"), color: seriesColor(tokens, 0), points: flat.equity },
                { name: t("conviction.sized"), color: seriesColor(tokens, 1), points: sized.equity },
              ]}
            />
          </Card>
          <Card title={t("conviction.compare")} padded={false}>
            <table className="w-full text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-3 py-2.5 font-medium first:pl-4">
                    <span className="sr-only">{t("conviction.figure")}</span>
                  </th>
                  <th className="px-3 py-2.5 text-right font-medium">{t("conviction.flat")}</th>
                  <th className="px-3 py-2.5 text-right font-medium last:pr-4">{t("conviction.sized")}</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    [<Explained key="sharpe" note={CONVICTION_NOTES.sizing}>{t("backtest.sharpe")}</Explained>, sharpe(data.sharpe_flat), sharpe(data.sharpe_sized)],
                    [t("backtest.return"), percent(flat.total_return, 1), percent(sized.total_return, 1)],
                    [t("backtest.drawdown"), percent(flat.metrics.max_drawdown, 1), percent(sized.metrics.max_drawdown, 1)],
                    [t("backtest.trades"), fmt.number(flat.statistics.count, 0), fmt.number(sized.statistics.count, 0)],
                    [t("backtest.exposure"), percent(flat.exposure), percent(sized.exposure)],
                  ] as const
                ).map(([label, left, right], index) => (
                  <tr key={index} className="border-b hairline last:border-0">
                    <th scope="row" className="px-3 py-2.5 text-left font-normal text-text-2 first:pl-4">
                      {label}
                    </th>
                    <td className="px-3 py-2.5 text-right tabular text-text">{left}</td>
                    <td className="px-3 py-2.5 text-right tabular text-text last:pr-4">{right}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>
      ) : null}

      {data.applied ? (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]">
          <Card title={t("conviction.sizes")} subtitle={fill(t("conviction.sizesNote"), { ...counts, floor: percent(data.floor) })}>
            {bins.length === 0 ? (
              <p className="text-[13px] text-text-2">{t("conviction.noneTaken")}</p>
            ) : (
              <HistogramChart label={t("conviction.sizes")} bins={bins} format={(value) => fmt.percent(value, 0)} markers={[]} />
            )}
          </Card>
          <Card title={t("conviction.sizes")} padded={false}>
            <dl className="divide-y hairline text-[13px]">
              {(
                [
                  [t("conviction.fig.taken"), fmt.number(summary.taken, 0)],
                  [t("conviction.fig.skipped"), fmt.number(summary.skipped, 0)],
                  [t("conviction.fig.meanSize"), percent(summary.mean, 1)],
                  [t("conviction.fig.medianSize"), percent(summary.median, 1)],
                  [t("conviction.fig.floor"), percent(data.floor)],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
                  <dt className="text-text-2">{label}</dt>
                  <dd className="tabular text-text">{value}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
