"use client";

import { useEffect, useMemo, useState } from "react";

import { VerdictCalibration } from "@/components/analysis/calibration";
import { useI18n } from "@/components/providers";
import { Badge, Card, Field, Input, PageHeader, ProblemAlert, Skeleton } from "@/components/ui";
import { useMethodology } from "@/lib/api/queries";
import { adrLabel, byArea, decisionHref, matches, type MethodNote } from "@/lib/util/methodology";

/**
 * How each figure is computed (ADR-0057): every note of the API's methodology, area by area,
 * with what it is, how it is computed and what it does not say. The figures of other screens
 * link here by the note's key (`/methodology#pbo`).
 */
export default function MethodologyPage() {
  const { t, locale } = useI18n();
  const methodology = useMethodology(locale);
  const [query, setQuery] = useState("");
  const groups = useMemo(() => byArea((methodology.data ?? []).filter((note) => matches(note, query))), [methodology.data, query]);
  const loaded = methodology.data !== undefined;

  useEffect(() => {
    // The notes arrive after the page: go to the one the address names once they are there.
    if (!loaded) return;
    const key = decodeURIComponent(window.location.hash.slice(1));
    if (key) document.getElementById(key)?.scrollIntoView();
  }, [loaded]);

  return (
    <>
      <PageHeader title={t("methodology.title")} subtitle={t("methodology.subtitle")} />
      {methodology.isError ? (
        <ProblemAlert error={methodology.error} onRetry={() => void methodology.refetch()} />
      ) : methodology.isLoading ? (
        <Skeleton className="h-[480px]" />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
          <nav aria-label={t("methodology.areas")} className="flex flex-col gap-4 self-start lg:sticky lg:top-20">
            <Field label={t("methodology.search")} htmlFor="methodology-search">
              <Input id="methodology-search" type="search" value={query} onChange={(event) => setQuery(event.target.value)} />
            </Field>
            <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-[13px] lg:flex-col">
              {groups.map((group) => (
                <li key={group.area}>
                  <a href={`#area-${group.area}`} className="text-accent hover:underline">
                    {group.title}
                  </a>{" "}
                  <span className="tabular text-muted">{group.notes.length}</span>
                </li>
              ))}
            </ul>
          </nav>
          <div className="flex min-w-0 flex-col gap-6">
            {groups.length === 0 ? (
              <p role="status" className="text-text-2">
                {t("methodology.empty")}
              </p>
            ) : (
              groups.map((group) => (
                <div key={group.area} id={`area-${group.area}`} className="scroll-mt-20">
                  <Card title={group.title}>
                    <div className="flex flex-col divide-y divide-[var(--border)]">
                      {group.notes.map((note) => (
                        <Note key={note.key} note={note} />
                      ))}
                    </div>
                  </Card>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </>
  );
}

/** The note whose figures the calibration's own section shows (ADR-0058). */
const CALIBRATION_NOTE = "verdict_calibration";

function Note({ note }: { note: MethodNote }) {
  const { t } = useI18n();
  const parts = [
    ["methodology.definition", note.definition],
    ["methodology.method", note.method],
    ["methodology.limits", note.limits],
  ] as const;
  return (
    <article id={note.key} aria-labelledby={`${note.key}-title`} className="scroll-mt-20 py-4 first:pt-0 last:pb-0">
      <h3 id={`${note.key}-title`} className="text-[15px] font-semibold text-text">
        {note.title}
      </h3>
      <dl className="mt-2 flex flex-col gap-2.5 text-[13px] leading-relaxed">
        {parts.map(([label, text]) => (
          <div key={label}>
            <dt className="text-xs font-medium text-text-2">{t(label)}</dt>
            <dd className="text-text">{text}</dd>
          </div>
        ))}
      </dl>
      {note.key === CALIBRATION_NOTE ? <VerdictCalibration /> : null}
      {note.references.length > 0 ? (
        <div className="mt-3">
          <p className="text-xs font-medium text-text-2">{t("methodology.references")}</p>
          <ul className="mt-1 flex flex-col gap-0.5 text-xs text-muted">
            {note.references.map((reference) => (
              <li key={reference}>{reference}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {note.decisions.map((decision) => (
          <a key={decision.number} href={decisionHref(decision)} target="_blank" rel="noreferrer" title={t("methodology.decision")} className="hover:underline">
            <Badge icon={false}>{adrLabel(decision.number)}</Badge>
          </a>
        ))}
        {note.figures.length > 0 ? (
          <details className="min-w-0 basis-full text-xs">
            <summary className="cursor-pointer text-text-2">{`${t("methodology.fields")} (${note.figures.length})`}</summary>
            <ul className="mt-1 flex flex-col gap-0.5">
              {note.figures.map((figure) => (
                <li key={figure} className="break-all font-mono text-muted">
                  {figure}
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </div>
    </article>
  );
}
