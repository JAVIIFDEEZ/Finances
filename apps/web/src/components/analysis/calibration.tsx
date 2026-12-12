"use client";

import { useState } from "react";

import { GroupedBars } from "@/components/charts/charts";
import { useI18n, useTheme } from "@/components/providers";
import { Badge, ProblemAlert, Segmented, Skeleton } from "@/components/ui";
import { useCalibration } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import {
  PRESETS,
  approvalOf,
  bands,
  falsePositives,
  lengths,
  policyOf,
  powerFrom,
  powerRates,
  withinLimit,
  type Approval,
  type Band,
  type Calibration,
  type Preset,
  type Procedure,
} from "@/lib/util/calibration";
import { COMPONENTS } from "@/lib/util/robustness";

/**
 * What the calibration of the robustness verdict measured (ADR-0058): the weights and
 * thresholds it chose next to CryptoWorld's, how often each says robust where there is nothing
 * to find, and how often where there is, by the true Sharpe ratio of the strategy tested and
 * the length of its history. Every chart has its table.
 */
export function VerdictCalibration() {
  const calibration = useCalibration();
  if (calibration.isError) return <ProblemAlert error={calibration.error} onRetry={() => void calibration.refetch()} />;
  if (calibration.data === undefined) return <Skeleton className="h-[420px]" />;
  return <Figures data={calibration.data} />;
}

const cell = "px-3 py-2";
const head = "px-3 py-2 font-medium";

function Figures({ data }: { data: Calibration }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const [preset, setPreset] = useState<Preset>("balanced");
  const [procedure, setProcedure] = useState<Procedure>("best");
  const [short, long] = [lengths(data)[0] ?? 0, lengths(data)[1]];
  const calibrated = policyOf(data, "calibrated");
  const theirs = policyOf(data, "cryptoworld");
  const limit = fmt.percent(data.limit, 0);
  const rate = (a: Approval | undefined) => (a === undefined || a.rate === null ? "—" : `${fmt.percent(a.rate, 1)} (${a.approved}/${a.tested})`);
  const bandLabel = (band: Band) =>
    band.truth === "losing"
      ? t("calibration.band.losing")
      : band.to === null
        ? fill(t("calibration.band.open"), { from: fmt.number(band.from, 1) })
        : fill(t("calibration.band.range"), { from: fmt.number(band.from, 1), to: fmt.number(band.to, 1) });
  const shown = bands(data);
  // How much data it takes: the calibrated policy's power on short and long histories, balanced.
  const needed = (() => {
    if (long === undefined) return null;
    const where = { policy: "calibrated", preset: "balanced", procedure } as const;
    const [inShort, inLong] = [powerFrom(data, { ...where, bars: short }, data.edge_worth_finding), powerFrom(data, { ...where, bars: long }, data.edge_worth_finding)];
    return inShort && inLong ? { bars: long, short: inShort, long: inLong } : null;
  })();
  const withLong = long !== undefined && preset === "balanced";
  const series = [
    { name: fill(t("calibration.series.calibrated"), { bars: fmt.number(short, 0) }), color: seriesColor(tokens, 0), values: powerRates(data, { policy: "calibrated", bars: short, preset, procedure }) },
    ...(withLong
      ? [{ name: fill(t("calibration.series.calibrated"), { bars: fmt.number(long, 0) }), color: seriesColor(tokens, 2), values: powerRates(data, { policy: "calibrated", bars: long, preset, procedure }) }]
      : []),
    { name: fill(t("calibration.series.cryptoworld"), { bars: fmt.number(short, 0) }), color: seriesColor(tokens, 1), values: powerRates(data, { policy: "cryptoworld", bars: short, preset, procedure }) },
  ];

  return (
    <section aria-labelledby="calibration-figures" className="mt-4 flex flex-col gap-5 rounded-md border hairline p-3 sm:p-4">
      <div>
        <h4 id="calibration-figures" className="text-[14px] font-semibold text-text">
          {t("calibration.title")}
        </h4>
        <p className="mt-1 text-xs leading-relaxed text-text-2">{fill(t("calibration.intro"), { worlds: fmt.number(data.worlds, 0), tests: fmt.number(data.tests, 0) })}</p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[320px] text-[13px]">
          <caption className="pb-2 text-left text-xs font-medium text-text-2">{t("calibration.policy")}</caption>
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className={head}>{t("robustness.col.control")}</th>
              <th className={`${head} text-right`}>{t("calibration.col.calibrated")}</th>
              <th className={`${head} text-right`}>{t("calibration.col.cryptoworld")}</th>
            </tr>
          </thead>
          <tbody>
            {COMPONENTS.map((component) => (
              <tr key={component} className="border-b hairline">
                <td className={`${cell} text-text`}>{t(`robustness.control.${component}` as MessageKey)}</td>
                <td className={`${cell} text-right tabular text-text`}>{fmt.percent(calibrated?.weights[component] ?? null, 0)}</td>
                <td className={`${cell} text-right tabular text-text-2`}>{fmt.percent(theirs?.weights[component] ?? null, 0)}</td>
              </tr>
            ))}
            <tr className="border-b hairline">
              <td className={`${cell} text-text`}>{t("calibration.robust_from")}</td>
              <td className={`${cell} text-right tabular text-text`}>{calibrated?.robust_from ?? "—"}</td>
              <td className={`${cell} text-right tabular text-text-2`}>{theirs?.robust_from ?? "—"}</td>
            </tr>
            <tr>
              <td className={`${cell} text-text`}>{t("calibration.fragile_from")}</td>
              <td className={`${cell} text-right tabular text-text`}>{calibrated?.fragile_from ?? "—"}</td>
              <td className={`${cell} text-right tabular text-text-2`}>{theirs?.fragile_from ?? "—"}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label={t("calibration.procedure")}
          value={procedure}
          onChange={setProcedure}
          options={[
            { value: "best", label: t("calibration.procedure.best") },
            { value: "each", label: t("calibration.procedure.each") },
          ]}
        />
        <Segmented label={t("calibration.preset")} value={preset} onChange={setPreset} options={PRESETS.map((p) => ({ value: p, label: t(`calibration.preset.${p}`) }))} />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[480px] text-[13px]">
          <caption className="pb-2 text-left text-xs font-medium text-text-2">{fill(t("calibration.false_positives"), { limit })}</caption>
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className={head}>{t("calibration.preset")}</th>
              <th className={`${head} text-right`}>{t("calibration.col.bars")}</th>
              <th className={`${head} text-right`}>{t("calibration.col.calibrated")}</th>
              <th className={head}>{t("calibration.col.interval")}</th>
              <th className={`${head} text-right`}>{t("calibration.col.cryptoworld")}</th>
            </tr>
          </thead>
          <tbody>
            {lengths(data).flatMap((bars) => falsePositives(data, "calibrated", bars, procedure)).map((a) => {
              const within = withinLimit(a, data.limit);
              return (
                <tr key={`${a.preset}-${a.bars}`} className="border-b hairline last:border-0">
                  <td className={`${cell} text-text`}>{t(`calibration.preset.${a.preset}`)}</td>
                  <td className={`${cell} text-right tabular text-text-2`}>{fmt.number(a.bars, 0)}</td>
                  <td className={`${cell} text-right tabular text-text`}>{rate(a)}</td>
                  <td className={`${cell} tabular text-text-2`}>
                    <span className="mr-2">{a.low === null || a.high === null ? "—" : `${fmt.percent(a.low, 1)} – ${fmt.percent(a.high, 1)}`}</span>
                    {within === null ? null : within ? (
                      <Badge tone="good">{fill(t("calibration.within"), { limit })}</Badge>
                    ) : (
                      <Badge tone="warning">{fill(t("calibration.beyond"), { limit })}</Badge>
                    )}
                  </td>
                  <td className={`${cell} text-right tabular text-text-2`}>{rate(approvalOf(data, { policy: "cryptoworld", bars: a.bars, preset: a.preset, procedure, band: null }))}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-col gap-3">
        <p className="text-xs font-medium text-text-2">{t("calibration.power")}</p>
        <GroupedBars
          categories={shown.map(bandLabel)}
          series={series.map((s) => ({ ...s, values: s.values.map((v) => v ?? 0) }))}
          format={(value) => fmt.percent(value, 0)}
          label={t("calibration.power")}
        />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[420px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className={head}>{t("calibration.col.band")}</th>
                {series.map((s) => (
                  <th key={s.name} className={`${head} text-right`}>
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((band) => (
                <tr key={band.key} className="border-b hairline last:border-0">
                  <td className={`${cell} text-text`}>{bandLabel(band)}</td>
                  <td className={`${cell} text-right tabular text-text`}>{rate(approvalOf(data, { policy: "calibrated", bars: short, preset, procedure, band: band.key }))}</td>
                  {withLong ? (
                    <td className={`${cell} text-right tabular text-text`}>{rate(approvalOf(data, { policy: "calibrated", bars: long, preset, procedure, band: band.key }))}</td>
                  ) : null}
                  <td className={`${cell} text-right tabular text-text-2`}>{rate(approvalOf(data, { policy: "cryptoworld", bars: short, preset, procedure, band: band.key }))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {needed ? (
          <p role="note" className="rounded-md bg-surface-2 px-3 py-2 text-xs leading-relaxed text-text-2">
            {fill(t("calibration.needed"), {
              edge: fmt.number(data.edge_worth_finding, 1),
              short: fmt.number(short, 0),
              long: fmt.number(needed.bars, 0),
              short_rate: fmt.percent(needed.short.rate, 0),
              long_rate: fmt.percent(needed.long.rate, 0),
            })}
          </p>
        ) : null}
      </div>

      <details className="text-xs">
        <summary className="cursor-pointer text-text-2">{t("calibration.truth")}</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[320px] text-[13px]">
            <thead className="text-left text-xs text-text-2">
              <tr className="border-b hairline">
                <th className={head}>{t("calibration.col.world")}</th>
                <th className={head}>{t("calibration.col.strategy")}</th>
                <th className={`${head} text-right`}>{t("calibration.col.band")}</th>
              </tr>
            </thead>
            <tbody>
              {data.truths.map((truth) => (
                <tr key={`${truth.persistence}-${truth.strategy}`} className="border-b hairline last:border-0">
                  <td className={`${cell} text-text`}>{fill(t(truth.persistence > 0 ? "calibration.momentum" : "calibration.reversion"), { p: fmt.number(truth.persistence, 1) })}</td>
                  <td className={`${cell} font-mono text-xs text-text-2`}>{truth.strategy}</td>
                  <td className={`${cell} text-right tabular text-text`}>{fmt.number(truth.true_sharpe, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
