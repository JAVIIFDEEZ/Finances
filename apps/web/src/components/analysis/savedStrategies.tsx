"use client";

import { FileText, Layers, Sprout, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { useI18n } from "@/components/providers";
import { Badge, Button, Card, Field, ProblemAlert, Segmented, Select, Skeleton } from "@/components/ui";
import { problemKind, useFixIncubation, useSavedStrategies } from "@/lib/api/queries";
import { fill } from "@/lib/i18n/messages";
import { MAX_MEMBERS, MIN_MEMBERS, pickOf, portfolioHref, selectionProblem } from "@/lib/util/champions";
import { dossierHref } from "@/lib/util/dossier";
import { noteHref } from "@/lib/util/methodology";
import {
  FIRST_SAVED,
  STANDING_FILTERS,
  canIncubate,
  filterSaved,
  incubationOf,
  marketOf,
  savedKey,
  savedMarkets,
  standingCounts,
  type SavedStrategy,
  type StandingFilter,
} from "@/lib/util/saved";

const TONE = { validated: "good", candidate: "warning" } as const;
const ALL_MARKETS = "";

function NoteHeader({ label, note }: { label: string; note: string }) {
  return (
    <Link href={noteHref(note)} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {label}
    </Link>
  );
}

/** The strategies picked by hand to hold together, by their key; kept across filters. */
type Picked = ReadonlyMap<string, SavedStrategy>;

function SavedTable({ strategies, picked, onPick }: { strategies: readonly SavedStrategy[]; picked: Picked; onPick: (strategy: SavedStrategy) => void }) {
  const { t, fmt } = useI18n();
  const router = useRouter();
  const incubate = useFixIncubation();
  const fix = (strategy: SavedStrategy) => {
    const request = incubationOf(strategy);
    if (request === null) return;
    incubate.mutate(request, { onSuccess: ({ incubation }) => router.push(`/incubation?id=${incubation.id}`) });
  };
  return (
    <>
      {/* Relative: the hidden header of the actions stays inside the scroll, not past the page. */}
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[820px] text-[13px]">
          <thead className="text-left text-xs text-text-2">
            <tr className="border-b hairline">
              <th className="w-0 py-2.5 pl-4 pr-0">
                <span className="sr-only">{t("laboratory.saved.pickColumn")}</span>
              </th>
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.market")}</th>
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.strategy")}</th>
              <th className="px-4 py-2.5 font-medium">{t("laboratory.col.standing")}</th>
              <th className="px-4 py-2.5 text-right font-medium">
                <NoteHeader label={t("laboratory.col.robustness")} note="robustness_score" />
              </th>
              <th className="px-4 py-2.5 text-right font-medium">
                <NoteHeader label={t("laboratory.col.fitness")} note="laboratory_fitness" />
              </th>
              <th className="px-4 py-2.5 text-right font-medium">
                <NoteHeader label={t("laboratory.col.holdoutSharpe")} note="laboratory_holdout" />
              </th>
              <th className="px-4 py-2.5 text-right font-medium">
                <NoteHeader label={t("laboratory.col.holdout")} note="laboratory_holdout" />
              </th>
              <th className="px-4 py-2.5 text-right font-medium">{t("laboratory.col.trades")}</th>
              {/* Sticky: the action stays in sight while the figures scroll beneath it. */}
              <th className="sticky right-0 bg-surface px-2 py-2.5">
                <span className="sr-only">{t("laboratory.col.actions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {strategies.map((strategy) => {
              const incubable = canIncubate(strategy);
              const action = incubable
                ? fill(t("laboratory.saved.incubateTitle"), { hash: strategy.definition_hash, market: marketOf(strategy) })
                : t("laboratory.saved.cannotIncubate");
              const key = savedKey(strategy);
              const pickLabel = fill(t("laboratory.saved.pickTitle"), { hash: strategy.definition_hash, market: marketOf(strategy) });
              return (
                <tr key={key} className={`border-b hairline last:border-0 ${picked.has(key) ? "bg-surface-2/60" : ""}`}>
                  <td className="py-2.5 pl-4 pr-0 align-top">
                    {/* The label widens the target to a finger's width on a touch screen. */}
                    <label className="-m-2 inline-flex cursor-pointer p-2 pointer-coarse:-m-3 pointer-coarse:p-3" title={pickLabel}>
                      <input
                        type="checkbox"
                        checked={picked.has(key)}
                        onChange={() => onPick(strategy)}
                        aria-label={pickLabel}
                        className="size-4 accent-[var(--accent)] pointer-coarse:size-5"
                      />
                    </label>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5">
                    <span className="font-mono font-medium text-text">{strategy.symbol}</span>
                    <span className="text-muted">{` · ${strategy.frequency}`}</span>
                    <span
                      className="block text-xs text-text-2 tabular"
                      title={fill(t("laboratory.saved.holdout"), { from: fmt.date(strategy.holdout_start), to: fmt.date(strategy.end) })}
                    >
                      {fill(t("laboratory.saved.found"), { when: fmt.date(strategy.recorded_at) })}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 font-mono text-xs text-text">
                    {strategy.definition_hash}
                    <span className="block font-sans text-text-2">{fill(t("laboratory.saved.rank"), { n: strategy.rank + 1 })}</span>
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge tone={TONE[strategy.standing]}>{t(`laboratory.standing.${strategy.standing}`)}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fill(t("robustness.score"), { score: strategy.score })}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(strategy.fitness, 2)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.number(strategy.holdout_sharpe, 2)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text">{fmt.signedPercent(strategy.holdout_return, 1)}</td>
                  <td className="px-4 py-2.5 text-right tabular text-text-2">{fmt.number(strategy.holdout_trades, 0)}</td>
                  <td className="sticky right-0 whitespace-nowrap bg-surface px-2 py-2.5 text-right">
                    <Link
                      href={dossierHref(strategy)}
                      aria-label={fill(t("laboratory.saved.dossierTitle"), { hash: strategy.definition_hash, market: marketOf(strategy) })}
                      title={fill(t("laboratory.saved.dossierTitle"), { hash: strategy.definition_hash, market: marketOf(strategy) })}
                      className="inline-flex h-7 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-text-2 transition-colors hover:bg-surface-2 hover:text-text pointer-coarse:h-[40px] pointer-coarse:px-3"
                    >
                      <FileText aria-hidden className="size-3.5" />
                      <span className="hidden 2xl:inline">{t("laboratory.saved.dossier")}</span>
                    </Link>
                    <Button size="sm" variant="ghost" disabled={!incubable || incubate.isPending} onClick={() => fix(strategy)} aria-label={action} title={action}>
                      <Sprout aria-hidden className="size-3.5" />
                      <span className="hidden 2xl:inline">{t("laboratory.saved.incubate")}</span>
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {incubate.error ? (
        <div className="px-4 pb-3">
          <ProblemAlert error={incubate.error} />
        </div>
      ) : null}
    </>
  );
}

/**
 * The strategies picked by hand, what holding them together needs, and the way to measure
 * them (ADR-0091): only the members are chosen; the weights are still decided on the bars
 * before the portfolio could be formed, and what counts is the record after it.
 */
function Selection({ picked, onClear }: { picked: Picked; onClear: () => void }) {
  const { t } = useI18n();
  const chosen = [...picked.values()];
  const problem = selectionProblem(chosen);
  const markets = new Set(chosen.map((strategy) => marketOf(strategy))).size;
  return (
    <div role="region" aria-label={t("laboratory.saved.selection")} className="mx-4 mt-3 flex flex-col gap-2 rounded-md border hairline bg-surface-2/40 p-3 text-[13px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-text">
          {fill(t("laboratory.saved.picked"), { n: chosen.length, markets, max: MAX_MEMBERS })}
        </p>
        <span className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" onClick={onClear}>
            <X aria-hidden className="size-3.5" />
            {t("laboratory.saved.clear")}
          </Button>
          {problem === null ? (
            <Link
              href={portfolioHref(chosen.map(pickOf))}
              className="inline-flex h-7 items-center gap-1.5 rounded-md bg-accent px-2.5 text-xs font-medium text-on-accent transition-colors hover:bg-accent-strong pointer-coarse:h-[40px] pointer-coarse:px-3"
            >
              <Layers aria-hidden className="size-3.5" />
              {t("laboratory.saved.measure")}
            </Link>
          ) : (
            <Button size="sm" variant="primary" disabled>
              <Layers aria-hidden className="size-3.5" />
              {t("laboratory.saved.measure")}
            </Button>
          )}
        </span>
      </div>
      {problem === null ? null : (
        <p role="status" className="flex items-start gap-1.5 text-xs text-text">
          <TriangleAlert aria-hidden className="mt-px size-3.5 shrink-0 text-warning" />
          {fill(t(`laboratory.saved.problem.${problem}`), { min: MIN_MEMBERS, max: MAX_MEMBERS })}
        </p>
      )}
      <p className="text-xs leading-relaxed text-text-2">{t("laboratory.saved.pickNote")}</p>
    </div>
  );
}

function SavedBody({ strategies }: { strategies: readonly SavedStrategy[] }) {
  const { t } = useI18n();
  const [standing, setStanding] = useState<StandingFilter>("all");
  const [market, setMarket] = useState(ALL_MARKETS);
  const [everything, setEverything] = useState(false);
  const markets = useMemo(() => savedMarkets(strategies), [strategies]);
  const chosen = markets.includes(market) ? market : null;
  const counts = useMemo(() => standingCounts(strategies, chosen), [strategies, chosen]);
  const kept = useMemo(() => filterSaved(strategies, standing, chosen), [strategies, standing, chosen]);
  const shown = everything ? kept : kept.slice(0, FIRST_SAVED);
  const [picked, setPicked] = useState<Picked>(new Map());
  const pick = (strategy: SavedStrategy) =>
    setPicked((current) => {
      const next = new Map(current);
      const key = savedKey(strategy);
      if (next.has(key)) next.delete(key);
      else next.set(key, strategy);
      return next;
    });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-3 px-4 pt-3">
        <div className="max-w-full overflow-x-auto">
          <Segmented
            label={t("laboratory.col.standing")}
            value={standing}
            onChange={setStanding}
            options={STANDING_FILTERS.map((value) => ({ value, label: fill(t(`laboratory.saved.filter.${value}`), { n: counts[value] }) }))}
          />
        </div>
        {markets.length > 1 ? (
          <Field label={t("laboratory.col.market")} htmlFor="saved-market">
            <Select id="saved-market" value={chosen ?? ALL_MARKETS} onChange={(event) => setMarket(event.target.value)}>
              <option value={ALL_MARKETS}>{t("laboratory.saved.allMarkets")}</option>
              {markets.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
      </div>
      {shown.length === 0 ? (
        <p className="px-4 pb-3 text-[13px] text-text-2">{t("laboratory.savedNone")}</p>
      ) : (
        <>
          {picked.size > 0 ? <Selection picked={picked} onClear={() => setPicked(new Map())} /> : null}
          <SavedTable strategies={shown} picked={picked} onPick={pick} />
          {kept.length > FIRST_SAVED ? (
            <div className="flex justify-end px-4 pb-3">
              <Button variant="ghost" size="sm" aria-expanded={everything} onClick={() => setEverything((open) => !open)}>
                {everything ? t("laboratory.saved.fewer") : fill(t("laboratory.saved.all"), { n: kept.length })}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

/**
 * The strategies the searches kept (ADR-0087), with the figures they were judged on the day
 * they were found, and a way to incubate one: nothing to show without a database.
 */
export function SavedStrategiesCard() {
  const { t } = useI18n();
  const saved = useSavedStrategies();
  if (problemKind(saved.error) === "persistence-not-configured") return null;
  const strategies = saved.data?.strategies ?? [];
  const bare = saved.isLoading || saved.isError || strategies.length === 0;
  return (
    <Card
      title={t("laboratory.saved")}
      subtitle={t("laboratory.savedNote")}
      padded={bare}
      actions={
        strategies.length > 0 ? (
          <Link href={portfolioHref()} className="inline-flex items-center gap-1.5 text-xs text-accent hover:underline">
            <Layers aria-hidden className="size-3.5" />
            {t("laboratory.saved.portfolio")}
          </Link>
        ) : undefined
      }
    >
      {saved.isLoading ? (
        <Skeleton className="h-24" />
      ) : saved.isError ? (
        <ProblemAlert error={saved.error} onRetry={() => void saved.refetch()} />
      ) : strategies.length === 0 ? (
        <p className="text-[13px] leading-relaxed text-text-2">{t("laboratory.savedEmpty")}</p>
      ) : (
        <SavedBody strategies={strategies} />
      )}
    </Card>
  );
}
