"use client";

import Link from "next/link";

import { useI18n } from "@/components/providers";
import { Badge, Card, Stat, StatGrid } from "@/components/ui";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { coverageGap, edgeOverBaseline, isDecided, setsAlwaysBoth, verdictTone, type Direction } from "@/lib/util/direction";
import { noteHref } from "@/lib/util/methodology";

/** A figure's name that leads to its note of the methodology (ADR-0057). */
export function Explained({ note, children }: { note: string; children: string }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}

type Row = { key: string; note: string; name: string; value: string; detail?: string };

/** Figures with their note, value and what to read them against. */
function Figures({ rows }: { rows: Row[] }) {
  const { t } = useI18n();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-[13px]">
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b hairline">
            <th className="px-4 py-2.5 font-medium">{t("direction.col.figure")}</th>
            <th className="px-4 py-2.5 text-right font-medium">{t("direction.col.value")}</th>
            <th className="px-4 py-2.5 font-medium">{t("direction.col.detail")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className="border-b hairline last:border-0">
              <td className="px-4 py-2.5 text-text">
                <Explained note={row.note}>{row.name}</Explained>
              </td>
              <td className="px-4 py-2.5 text-right tabular text-text">{row.value}</td>
              <td className="px-4 py-2.5 tabular text-text-2">{row.detail ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The direction model on a symbol (ADR-0069): its call on the last bar, what its answers on
 * bars it did not see are worth against the majority class and persistence, its calibration
 * and conformal sets, and the features it owes its accuracy to.
 */
export function DirectionResult({ data }: { data: Direction }) {
  const { t, fmt } = useI18n();
  const assessment = data.assessment;
  const bars = fill(t("direction.bars"), { bars: fmt.number(data.bars, 0), rows: fmt.number(data.rows, 0) });
  const subtitle = `${data.symbol} · ${fill(t("direction.horizonOf"), { horizon: fmt.number(data.horizon, 0) })} · ${fmt.date(String(data.last))}`;
  const call = data.call ? t(`direction.call.${data.call}` as MessageKey) : t("direction.call.none");

  if (data.refusal || !assessment) {
    return (
      <Card title={t("direction.title")} subtitle={subtitle}>
        <p role="note" className="rounded-md bg-surface-2 px-3 py-2 text-[13px] leading-relaxed text-text-2">
          {data.refusal ? t(`direction.refusal.${data.refusal}` as MessageKey) : t("direction.refusal.no_test")} {bars}
        </p>
      </Card>
    );
  }

  const hit = assessment.hit_rate;
  const edge = edgeOverBaseline(hit);
  const persistence = assessment.persistence;
  const calibration = assessment.calibration;
  const conformal = assessment.conformal;
  const gap = coverageGap(conformal);
  const percent = (value: number | null | undefined) => fmt.percent(value ?? null, 1);
  const rows: Row[] = [
    {
      key: "hit",
      note: "direction_hit_rate",
      name: t("direction.hitRate"),
      value: percent(hit.accuracy),
      detail: fill(t("direction.ci"), { low: percent(hit.low), high: percent(hit.high), rows: fmt.number(hit.observations, 0) }),
    },
    {
      key: "baseline",
      note: "direction_hit_rate",
      name: t("direction.baseline"),
      value: percent(hit.baseline),
      detail: fill(t("direction.edge"), { edge: fmt.signedPercent(edge.edge, 1), low: fmt.signedPercent(edge.low, 1), high: fmt.signedPercent(edge.high, 1) }),
    },
    {
      key: "persistence",
      note: "direction_persistence",
      name: t("direction.persistence"),
      value: persistence ? percent(persistence.accuracy) : "—",
      detail: persistence
        ? fill(t("direction.persistenceDetail"), {
            p: fmt.number(persistence.p_value, 3),
            model: fmt.number(persistence.model_only, 0),
            persistence: fmt.number(persistence.persistence_only, 0),
          })
        : undefined,
    },
    { key: "auc", note: "direction_calibration", name: t("direction.auc"), value: fmt.number(calibration.auc ?? null, 3) },
    {
      key: "brier",
      note: "direction_calibration",
      name: t("direction.brier"),
      value: fmt.number(calibration.brier ?? null, 3),
      detail: t(calibration.nested ? "direction.brier.nested" : "direction.brier.inSample"),
    },
  ];
  if (conformal) {
    rows.push(
      {
        key: "coverage",
        note: "conformal_sets",
        name: t("direction.coverage"),
        value: percent(conformal.holdout?.covered),
        detail: setsAlwaysBoth(conformal)
          ? t("direction.coverage.alwaysBoth")
          : fill(t(conformal.degenerate ? "direction.coverageDetail.degenerate" : "direction.coverageDetail"), {
              promised: percent(1 - conformal.alpha),
              gap: gap === null ? "—" : fmt.signedPercent(gap, 1),
              size: fmt.number(conformal.holdout?.mean_size ?? null, 2),
            }),
      },
      {
        key: "adaptive",
        note: "conformal_sets",
        name: t("direction.adaptive"),
        value: percent(conformal.adaptive_error),
        detail: fill(t("direction.adaptiveDetail"), { alpha: percent(conformal.alpha) }),
      },
    );
  }
  if (data.walk_forward) {
    rows.push({
      key: "folds",
      note: "direction_model",
      name: t("direction.folds"),
      value: fmt.number(data.walk_forward.folds.length, 0),
      detail: data.walk_forward.folds.map((fold) => percent(fold)).join(" · "),
    });
  }

  return (
    <div className="flex flex-col gap-6">
      <Card
        title={t("direction.title")}
        subtitle={subtitle}
        actions={
          <Link href={noteHref("direction_model")} className="text-xs text-accent hover:underline">
            {t("direction.how")}
          </Link>
        }
      >
        <StatGrid>
          <Stat label={t("direction.call")} value={call} detail={isDecided(data.call) ? undefined : t(`direction.abstention.${data.call ?? "neutral"}` as MessageKey)} />
          <Stat label={t("direction.probability")} value={percent(data.probability)} detail={t("direction.probabilityDetail")} />
          <Stat label={t("direction.hitRate")} value={percent(hit.accuracy)} detail={fill(t("direction.against"), { baseline: percent(hit.baseline) })} />
          <Stat label={t("direction.rows")} value={fmt.number(data.rows, 0)} detail={bars} />
        </StatGrid>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Badge tone={verdictTone(assessment.verdict)}>{t(`direction.verdict.${assessment.verdict}` as MessageKey)}</Badge>
          {data.adjusted ? <Badge tone="neutral">{t("direction.adjusted")}</Badge> : null}
        </div>
        <p role="note" className="mt-4 rounded-md bg-[color-mix(in_srgb,var(--warning)_18%,transparent)] px-3 py-2 text-[13px] leading-relaxed text-text">
          {t("direction.caution")}
        </p>
        {data.kept === undefined ? null : (
          <p role="status" className="mt-3 text-[13px] leading-relaxed text-text-2">
            {data.kept
              ? fill(t(data.kept.new ? "direction.kept.new" : "direction.kept.again"), { due: fmt.dateTime(data.kept.due) })
              : t("direction.kept.none")}
          </p>
        )}
      </Card>

      <Card title={t("direction.worth")} padded={false}>
        <Figures rows={rows} />
      </Card>

      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-2">
        <Card title={t("direction.importance")} padded={false}>
          {data.importance.length === 0 ? (
            <p className="px-4 py-3 text-[13px] text-text-2">{t("direction.importance.none")}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[420px] text-[13px]">
                <thead className="text-left text-xs text-text-2">
                  <tr className="border-b hairline">
                    <th className="px-4 py-2.5 font-medium">
                      <Explained note="feature_importance">{t("direction.col.group")}</Explained>
                    </th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("direction.col.importance")}</th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("direction.col.p")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.importance.map((group) => (
                    <tr key={group.features.join(",")} className="border-b hairline last:border-0">
                      <td className="px-4 py-2.5 text-text">
                        {group.features.join(", ")}
                        {group.significant ? <span className="ml-2 text-xs text-good-text">{t("direction.significant")}</span> : null}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(group.importance, 1)}</td>
                      <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(group.p_value ?? null, 3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title={t("direction.drivers")} padded={false}>
          {data.drivers.length === 0 ? (
            <p className="px-4 py-3 text-[13px] text-text-2">{t("direction.drivers.none")}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[320px] text-[13px]">
                <thead className="text-left text-xs text-text-2">
                  <tr className="border-b hairline">
                    <th className="px-4 py-2.5 font-medium">
                      <Explained note="feature_importance">{t("direction.col.feature")}</Explained>
                    </th>
                    <th className="px-4 py-2.5 text-right font-medium">{t("direction.col.contribution")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.drivers.map((driver) => (
                    <tr key={driver.feature} className="border-b hairline last:border-0">
                      <td className="px-4 py-2.5 text-text">{driver.feature}</td>
                      <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(driver.contribution, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
