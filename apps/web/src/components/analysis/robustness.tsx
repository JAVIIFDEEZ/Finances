"use client";

import Link from "next/link";

import { BacktestResult } from "@/components/analysis/backtest";
import { LuckOfTheSearch } from "@/components/analysis/luck";
import { NullDistribution } from "@/components/analysis/nullDistribution";
import { useI18n } from "@/components/providers";
import { Badge, Card } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { CONTROL_NOTES, noteHref } from "@/lib/util/methodology";
import { percentileRank } from "@/lib/util/nullDistribution";
import {
  COMPONENTS,
  comparedWith,
  componentScore,
  findingValues,
  verdictTone,
  worstDrift,
  type ComponentCode,
  type Finding,
  type Robustness,
} from "@/lib/util/robustness";

/**
 * Whether a strategy can be believed (ADR-0055): the verdict and why, the Sharpe ratio with its
 * uncertainty and the configurations it was compared with, every control with its figure, its
 * walk-forward fold by fold, and the backtest it judged. The figures sit in tables: the verdict
 * is read, not guessed from a chart.
 */
export function RobustnessResult({ data }: { data: Robustness }) {
  const { t, fmt } = useI18n();
  const verdict = data.verdict;
  const phrase = (finding: Finding) => fill(t(`finding.${finding}` as MessageKey), findingValues(finding, data, fmt));
  const weaknesses = verdict.weaknesses.map(phrase);
  const strengths = verdict.strengths.map(phrase);
  const sharpe = data.backtest.significance;
  const compared = comparedWith(data);
  const worst = worstDrift(data);

  const explanation = (() => {
    if (verdict.verdict === "robust") {
      if (strengths.length === 0) return t("robustness.explain.robust_bare");
      return fill(t("robustness.explain.robust"), { strengths: strengths.slice(0, 2).join(t("robustness.and")) });
    }
    const key = `robustness.explain.${verdict.verdict}`;
    const [main] = weaknesses;
    if (main === undefined) return t(`${key}_bare` as MessageKey);
    return fill(t(key as MessageKey), { weakness: main });
  })();

  const figure = (component: ComponentCode): string => {
    switch (component) {
      case "pbo":
        return data.overfitting
          ? fill(t("robustness.figure.pbo"), {
              pbo: fmt.percent(data.overfitting.pbo, 0),
              combinations: fmt.number(data.overfitting.combinations, 0),
              configurations: fmt.number(data.overfitting.configurations, 0),
            })
          : "—";
      case "dsr":
        return data.deflated ? fill(t("robustness.figure.dsr"), { dsr: fmt.number(data.deflated.dsr, 2), trials: fmt.number(data.deflated.trials, 0) }) : "—";
      case "walk_forward":
        return data.walk_forward.efficiency != null
          ? fill(t("robustness.figure.walk_forward"), {
              efficiency: fmt.number(data.walk_forward.efficiency, 2),
              inside: fmt.number(data.walk_forward.in_sample_sharpe ?? null, 2),
              outside: fmt.number(data.walk_forward.out_of_sample_sharpe ?? null, 2),
            })
          : "—";
      case "bootstrap":
        return data.bootstrap
          ? fill(t("robustness.figure.bootstrap"), { share: fmt.percent(data.bootstrap.profit_share, 0), simulations: fmt.number(data.bootstrap.simulations, 0) })
          : "—";
      case "permutation":
        return data.permutation.p_value != null && data.permutation.percentile != null
          ? fill(t("robustness.figure.permutation"), {
              p: fmt.number(data.permutation.p_value, 3),
              percentile: fmt.number(percentileRank(data.permutation.percentile), 0),
              permutations: fmt.number(data.permutation.permutations, 0),
            })
          : "—";
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <Card title={t("robustness.title")} subtitle={`${data.backtest.symbol} · ${data.backtest.definition_hash}`}>
        <div className="flex flex-wrap items-center gap-3">
          <Badge tone={verdictTone(verdict.verdict)}>{t(`robustness.verdict.${verdict.verdict}` as MessageKey)}</Badge>
          <span className="tabular text-2xl font-semibold text-text">{fill(t("robustness.score"), { score: verdict.score })}</span>
        </div>
        <p className="mt-3 text-[13px] leading-relaxed text-text">{explanation}</p>
        <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
          {(
            [
              ["robustness.weaknesses", weaknesses],
              ["robustness.strengths", strengths],
            ] as const
          ).map(([title, items]) => (
            <div key={title}>
              <p className="text-xs font-medium text-text-2">{t(title)}</p>
              {items.length === 0 ? (
                <p className="mt-1 text-[13px] text-muted">{t("robustness.none")}</p>
              ) : (
                <ul className="mt-1 list-disc pl-5 text-[13px] leading-relaxed text-text">
                  {items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
        {sharpe.sharpe != null ? (
          <p className="mt-4 text-[13px] leading-relaxed text-text-2">
            {fill(t(`robustness.sharpe.${data.trials}` as MessageKey), {
              sharpe: fmt.number(sharpe.sharpe, 2),
              low: fmt.number(sharpe.low ?? null, 2),
              high: fmt.number(sharpe.high ?? null, 2),
              observations: fmt.number(sharpe.bars, 0),
              trials: fmt.number(data.deflated?.trials ?? null, 0),
            })}
          </p>
        ) : null}
        <p role="note" className="mt-3 rounded-md bg-surface-2 px-3 py-2 text-xs leading-relaxed text-text-2">
          {fill(t(`robustness.trials.${data.trials}` as MessageKey), { count: fmt.number(compared, 0) })}
        </p>
      </Card>

      <Card
        title={t("robustness.controls")}
        subtitle={fill(t(`robustness.method.${verdict.policy}`), { robust: verdict.robust_from, fragile: verdict.fragile_from })}
        actions={
          <Link href={noteHref("verdict_calibration")} className="text-xs text-accent hover:underline">
            {t("robustness.calibration")}
          </Link>
        }
        padded={false}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className="px-4 py-2.5 font-medium">{t("robustness.col.control")}</th>
                <th className="px-4 py-2.5 font-medium">{t("robustness.col.figure")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("robustness.col.part")}</th>
                <th className="px-4 py-2.5 text-right font-medium">{t("robustness.col.weight")}</th>
              </tr>
            </thead>
            <tbody>
              {COMPONENTS.map((component) => (
                <tr key={component} className="border-b hairline">
                  <td className="px-4 py-2.5 text-text">
                    <Explained note={CONTROL_NOTES[component]}>{t(`robustness.control.${component}` as MessageKey)}</Explained>
                  </td>
                  <td className="px-4 py-2.5 tabular text-text-2">{figure(component)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(componentScore(data, component), 0)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.percent(verdict.weights[component] ?? null, 0)}</td>
                </tr>
              ))}
              <tr className="border-b hairline">
                <td className="px-4 py-2.5 text-text">
                  <Explained note={CONTROL_NOTES.lookahead}>{t("robustness.control.lookahead")}</Explained>
                </td>
                <td className="px-4 py-2.5 tabular text-text-2">
                  {data.bias.checked > 0 ? fill(t("robustness.figure.lookahead"), { leaks: fmt.number(data.bias.leaks, 0), checked: fmt.number(data.bias.checked, 0) }) : "—"}
                </td>
                <td className="px-4 py-2.5 text-right text-text-2">—</td>
                <td className="px-4 py-2.5 text-right text-text-2">—</td>
              </tr>
              <tr className="last:border-0">
                <td className="px-4 py-2.5 text-text">
                  <Explained note={CONTROL_NOTES.drift}>{t("robustness.control.drift")}</Explained>
                </td>
                <td className="px-4 py-2.5 tabular text-text-2">{worst ? fill(t("robustness.figure.drift"), { drift: fmt.percent(worst.drift, 1), indicator: worst.indicator }) : "—"}</td>
                <td className="px-4 py-2.5 text-right text-text-2">—</td>
                <td className="px-4 py-2.5 text-right text-text-2">—</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <Card
        title={t("null.title")}
        subtitle={t("null.subtitle")}
        actions={
          <Link href={noteHref(CONTROL_NOTES.permutation)} className="text-xs text-accent hover:underline">
            {t("methodology.link")}
          </Link>
        }
      >
        <NullDistribution test={data.permutation} label={t("null.chart")} />
      </Card>

      <Card
        title={t("luck.title")}
        subtitle={t("luck.subtitle")}
        actions={
          <Link href={noteHref(CONTROL_NOTES.dsr)} className="text-xs text-accent hover:underline">
            {t("methodology.link")}
          </Link>
        }
      >
        <LuckOfTheSearch deflated={data.deflated} label={t("luck.chart")} />
      </Card>

      {data.walk_forward.folds.length > 0 ? (
        <Card title={t("robustness.folds")} padded={false}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[420px] text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("robustness.fold.test")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("robustness.fold.inside")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">{t("robustness.fold.outside")}</th>
                </tr>
              </thead>
              <tbody>
                {data.walk_forward.folds.map((fold) => (
                  <tr key={String(fold.test_start)} className="border-b hairline last:border-0">
                    <td className="px-4 py-2.5 tabular text-text-2">{`${fmt.date(fold.test_start)} – ${fmt.date(fold.test_end)}`}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(fold.in_sample ?? null, 2)}</td>
                    <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(fold.out_of_sample ?? null, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}

      <BacktestResult data={data.backtest} />
    </div>
  );
}

/** A figure's name that leads to its note of the methodology (ADR-0057). */
export function Explained({ note, children }: { note: string; children: string }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}
