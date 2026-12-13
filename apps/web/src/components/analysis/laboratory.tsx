"use client";

import Link from "next/link";

import { useI18n } from "@/components/providers";
import { Badge, Card, Stat, StatGrid } from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { searchTrials } from "@/lib/util/laboratory";
import { noteHref } from "@/lib/util/methodology";

export type Laboratory = Schemas["LaboratoryOut"];
type Standing = Laboratory["gated"][number]["standing"];

const TONE: Record<Standing, "good" | "warning" | "neutral"> = {
  validated: "good",
  candidate: "warning",
  rejected: "neutral",
};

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

      <Card title={t("laboratory.candidates")} padded={false}>
        {data.gated.length === 0 ? (
          <p className="px-4 py-3 text-[13px] text-text-2">{t("laboratory.none")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-[13px]">
              <thead className="text-left text-xs text-text-2">
                <tr className="border-b hairline">
                  <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    <Link href={noteHref("laboratory_fitness")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
                      {t("laboratory.col.fitness")}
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
