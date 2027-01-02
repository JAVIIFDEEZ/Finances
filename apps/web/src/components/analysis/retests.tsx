"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { BacktestResult } from "@/components/analysis/backtest";
import { Explained } from "@/components/analysis/direction";
import { useI18n } from "@/components/providers";
import { Badge, Card } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { noteHref } from "@/lib/util/methodology";
import { checksOf, checkTone, headline, REGIMES, RETEST_NOTES, RETESTS, survival, survivalTone, type RetestCode, type Retests } from "@/lib/util/retests";

/** Figures of one retest, as label and value pairs that wrap on a phone. */
function Figures({ title, note, children }: { title: string; note: string; children: ReactNode }) {
  return (
    <section className="border-t hairline px-4 py-3 first:border-0">
      <h4 className="text-xs font-medium text-text-2">
        <Explained note={note}>{title}</Explained>
      </h4>
      <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-2 text-[13px] sm:grid-cols-4">{children}</dl>
    </section>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular text-text">{value}</dd>
    </div>
  );
}

/**
 * What a strategy's result depends on (ADR-0063): whether it survives its retests, what each
 * one measured against what it needs, the figures behind them, its result by volatility regime
 * and the backtest they started from. A retest that could not measure says so; it never reads
 * as passed.
 */
export function RetestsResult({ data }: { data: Retests }) {
  const { t, fmt } = useI18n();
  const ended = survival(data);
  const checks = checksOf(data);
  const failed = RETESTS.filter((retest) => checks[retest] === false).map((retest) => t(`retests.name.${retest}` as MessageKey));
  const sharpe = (value: number | null | undefined) => fmt.number(value ?? null, 2);
  const percent = (value: number | null | undefined, digits = 0) => fmt.percent(value ?? null, digits);

  const measuredText = (retest: RetestCode): string => {
    const found = headline(data, retest);
    if (found === null) return t(`retests.unmeasured.${retest}` as MessageKey);
    if (retest === "temporal_stability" && data.stability) {
      return fill(t("retests.measured.temporal_stability"), {
        positive: fmt.number(data.stability.positive, 0),
        count: fmt.number(found.count, 0),
        concentration: percent(data.stability.concentration),
      });
    }
    return fill(t(`retests.measured.${retest}` as MessageKey), {
      share: percent(found.share),
      count: fmt.number(found.count, 0),
      threshold: percent(found.threshold),
    });
  };

  const noise = data.noise;
  const starting = data.starting_bar;
  const skipped = data.skipped;
  const sensitivity = data.sensitivity;
  const stability = data.stability;
  const regimes = data.regimes;

  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("retests.title")}
        subtitle={`${data.backtest.symbol} · ${data.backtest.definition_hash}`}
        actions={
          <Link href={noteHref(RETEST_NOTES.cascade)} className="text-xs text-accent hover:underline">
            {t("retests.how")}
          </Link>
        }
      >
        <Badge tone={survivalTone(ended)}>{t(`retests.survival.${ended}` as MessageKey)}</Badge>
        <p className="mt-3 text-[13px] leading-relaxed text-text">
          {ended === "failed"
            ? fill(t("retests.explain.failed"), { count: fmt.number(failed.length, 0), total: fmt.number(RETESTS.length, 0), failed: failed.join(", ") })
            : t(`retests.explain.${ended}` as MessageKey)}
        </p>
      </Card>

      <Card title={t("retests.checks")} subtitle={t("retests.checksNote")} padded={false}>
        <div className="@container overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">{t("retests.col.retest")}</th>
                <th className="px-4 py-2.5 font-medium">{t("retests.col.result")}</th>
                <th className="hidden px-4 py-2.5 font-medium @xl:table-cell">{t("retests.col.measured")}</th>
              </tr>
            </thead>
            <tbody>
              {RETESTS.map((retest) => {
                const passed = checks[retest];
                const outcome = passed === true ? "passed" : passed === false ? "failed" : "unmeasured";
                return (
                  <tr key={retest} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 align-top text-text">
                      <Explained note={RETEST_NOTES[retest]}>{t(`retests.name.${retest}` as MessageKey)}</Explained>
                      {/* On a phone what it measured goes under its name: a third column would squeeze it. */}
                      <span className="mt-0.5 block text-xs text-text-2 @xl:hidden">{measuredText(retest)}</span>
                    </td>
                    <td className="px-4 py-2.5 align-top">
                      <Badge tone={checkTone(passed)}>{t(`retests.outcome.${outcome}` as MessageKey)}</Badge>
                    </td>
                    <td className="hidden px-4 py-2.5 align-top tabular text-text-2 @xl:table-cell">{measuredText(retest)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {noise || starting || skipped || sensitivity || stability ? (
        <Card title={t("retests.figures")} subtitle={t("retests.figuresNote")} padded={false}>
          {noise ? (
            <Figures title={t("retests.name.noise")} note={RETEST_NOTES.noise}>
              <Figure label={t("retests.observed")} value={sharpe(noise.observed)} />
              <Figure label={t("retests.median")} value={sharpe(noise.median)} />
              <Figure label={t("retests.p5")} value={sharpe(noise.p5)} />
              <Figure label={t("retests.degradation")} value={percent(noise.degradation)} />
              <Figure label={t("retests.noiseSize")} value={fill(t("retests.noiseSizeValue"), { fraction: percent(noise.fraction), amplitude: fmt.number(noise.amplitude, 4) })} />
            </Figures>
          ) : null}
          {starting ? (
            <Figures title={t("retests.name.starting_bar")} note={RETEST_NOTES.starting_bar}>
              {starting.starts.map((start) => (
                <Figure key={start.offset} label={fill(t("retests.start"), { offset: fmt.number(start.offset, 0) })} value={sharpe(start.sharpe)} />
              ))}
              <Figure label={t("retests.mean")} value={sharpe(starting.mean)} />
              <Figure label={t("retests.deviation")} value={sharpe(starting.deviation)} />
              <Figure label={t("retests.worst")} value={sharpe(starting.worst)} />
            </Figures>
          ) : null}
          {skipped ? (
            <Figures title={t("retests.name.skipped_trades")} note={RETEST_NOTES.skipped_trades}>
              <Figure label={t("retests.trades")} value={fill(t("retests.tradesValue"), { kept: fmt.number(skipped.kept, 0), trades: fmt.number(skipped.trades, 0) })} />
              <Figure label={t("retests.total")} value={fmt.signedPercent(skipped.total, 1)} />
              <Figure label={t("retests.medianTotal")} value={fmt.signedPercent(skipped.median, 1)} />
              <Figure label={t("retests.p5Total")} value={fmt.signedPercent(skipped.p5, 1)} />
            </Figures>
          ) : null}
          {sensitivity ? (
            <Figures title={t("retests.name.parameter_sensitivity")} note={RETEST_NOTES.parameter_sensitivity}>
              <Figure label={t("retests.neighbours")} value={fill(t("retests.neighboursValue"), { tested: fmt.number(sensitivity.sharpes.length, 0), rejected: fmt.number(sensitivity.rejected, 0) })} />
              <Figure label={t("retests.mean")} value={sharpe(sensitivity.mean)} />
              <Figure label={t("retests.p5")} value={sharpe(sensitivity.p5)} />
              <Figure label={t("retests.degradation")} value={percent(sensitivity.degradation)} />
            </Figures>
          ) : null}
          {stability ? (
            <Figures title={t("retests.name.temporal_stability")} note={RETEST_NOTES.temporal_stability}>
              {stability.profits.map((profit, index) => (
                <Figure
                  key={index}
                  label={fill(t(index === stability.best ? "retests.periodBest" : index === stability.worst ? "retests.periodWorst" : "retests.period"), { period: fmt.number(index + 1, 0) })}
                  value={fmt.signedPercent(profit, 1)}
                />
              ))}
              <Figure label={t("retests.concentration")} value={percent(stability.concentration)} />
            </Figures>
          ) : null}
        </Card>
      ) : null}

      {regimes ? (
        <Card
          title={t("retests.regimes")}
          subtitle={fill(t("retests.regimesNote"), {
            current: t(`retests.regime.${regimes.current}` as MessageKey),
            calm: percent(regimes.calm_below, 2),
            turbulent: percent(regimes.turbulent_above, 2),
            switches: fmt.number(regimes.switches, 0),
          })}
          actions={
            <Link href={noteHref(RETEST_NOTES.regimes)} className="text-xs text-accent hover:underline">
              {t("retests.how")}
            </Link>
          }
          padded={false}
        >
          {regimes.by_regime ? (
            <div className="@container overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="text-left text-xs text-text-2">
                  <tr className="border-b hairline">
                    <th className="px-4 py-2.5 font-medium">{t("retests.col.regime")}</th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("retests.col.bars")}</th>
                    <th className="hidden px-4 py-2.5 text-right font-medium @xl:table-cell">{t("retests.col.mean")}</th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("retests.col.total")}</th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("retests.col.sharpe")}</th>
                  </tr>
                </thead>
                <tbody>
                  {REGIMES.map((regime) => {
                    const part = regimes.by_regime?.find((found) => found.regime === regime);
                    return (
                      <tr key={regime} className="border-b hairline last:border-0">
                        <td className="px-4 py-2.5 align-top text-text">{t(`retests.regime.${regime}` as MessageKey)}</td>
                        <td className="px-4 py-2.5 text-right align-top tabular text-text">
                          {fmt.number(part?.bars ?? 0, 0)}
                          <span className="block text-xs text-muted">{percent(part?.share)}</span>
                        </td>
                        <td className="hidden px-4 py-2.5 text-right align-top tabular text-text-2 @xl:table-cell">{fmt.signedPercent(part?.mean ?? null, 3)}</td>
                        <td className="px-4 py-2.5 text-right align-top tabular text-text">{fmt.signedPercent(part?.total ?? null, 1)}</td>
                        <td className="px-4 py-2.5 text-right align-top tabular text-text">{sharpe(part?.sharpe)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="px-4 py-3 text-[13px] text-text-2">{t("retests.noRegimeResult")}</p>
          )}
        </Card>
      ) : null}

      <BacktestResult data={data.backtest} />
    </div>
  );
}
