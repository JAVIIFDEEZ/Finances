"use client";

/**
 * The issuer behind an instrument (ADR-0086): its name, classes, seat, registers and the
 * documents it filed, each linked to the regulator. A snapshot of its source: only the
 * former names and the filings carry their dates; the rest is today's.
 */

import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";

import { useI18n } from "@/components/providers";
import { Badge, Button, Card, ProblemAlert, Refreshing, Segmented, Skeleton } from "@/components/ui";
import { isNotFound, useProfile } from "@/lib/api/queries";
import { fill, type MessageKey } from "@/lib/i18n/messages";
import { noteHref } from "@/lib/util/methodology";
import {
  classText,
  FILING_FILTERS,
  filterCounts,
  filterFilings,
  fiscalYearEndText,
  formKind,
  identifierRows,
  isAmendment,
  FIRST_FILINGS,
  isKnownItem,
  lastReport,
  ownDescription,
  placeText,
  type Classification,
  type Filing,
  type FilingFilter,
  type Profile,
} from "@/lib/util/profile";

/** A fact of the issuer: its name above, its value below, in the size of body text. */
function Fact({ label, children, detail }: { label: string; children: ReactNode; detail?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-xs text-text-2">{label}</dt>
      <dd className="text-sm font-medium break-words text-text">{children}</dd>
      {detail ? <dd className="text-xs text-muted">{detail}</dd> : null}
    </div>
  );
}

function ClassFact({ label, found }: { label: string; found: Classification | null | undefined }) {
  const { t } = useI18n();
  return (
    <Fact label={label} detail={found ? fill(t("profile.scheme"), { scheme: found.scheme }) : undefined}>
      {classText(found)}
    </Fact>
  );
}

/** What a filing is about: its own description, or the items of a current report. */
function About({ filing }: { filing: Filing }) {
  const { t } = useI18n();
  const kind = formKind(filing.form);
  if (filing.items.length > 0) {
    return (
      <ul className="flex flex-col gap-0.5">
        {filing.items.map((item) => (
          <li key={item}>
            <span className="tabular text-muted">{item}</span>{" "}
            {isKnownItem(item) ? t(`profile.items.${item}` as MessageKey) : fill(t("profile.item"), { item })}
          </li>
        ))}
      </ul>
    );
  }
  const own = ownDescription(filing);
  if (own) return <span>{own}</span>;
  return <span className="text-muted">{kind ? "—" : t("profile.formUnknown")}</span>;
}

function FilingsTable({ filings }: { filings: readonly Filing[] }) {
  const { t, fmt } = useI18n();
  return (
    <div className="-mx-4 overflow-x-auto border-y hairline">
      <table className="w-full min-w-[640px] text-[13px]">
        <caption className="sr-only">{t("profile.filings")}</caption>
        <thead className="text-xs text-text-2">
          <tr className="border-b hairline">
            <th scope="col" className="px-4 py-2 text-left font-medium">{t("profile.col.form")}</th>
            <th scope="col" className="px-3 py-2 text-left font-medium">{t("profile.col.filed")}</th>
            <th scope="col" className="px-3 py-2 text-left font-medium">{t("profile.col.period")}</th>
            <th scope="col" className="px-3 py-2 text-left font-medium">{t("profile.col.about")}</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">{t("profile.col.document")}</th>
          </tr>
        </thead>
        <tbody>
          {filings.map((filing) => {
            const kind = formKind(filing.form);
            return (
              <tr key={filing.accession} className="border-b hairline align-top last:border-0">
                <th scope="row" className="px-4 py-2 text-left font-normal">
                  <span className="block font-medium whitespace-nowrap text-text">{filing.form}</span>
                  <span className="block text-xs text-muted">
                    {kind ? t(`profile.kind.${kind}`) : null}
                    {isAmendment(filing.form) ? ` · ${t("profile.amendment")}` : null}
                  </span>
                </th>
                <td className="tabular px-3 py-2 whitespace-nowrap text-text" title={fill(t("profile.acceptedAt"), { at: fmt.dateTime(filing.accepted) })}>
                  {fmt.date(filing.filed)}
                </td>
                <td className="tabular px-3 py-2 whitespace-nowrap text-text-2">{fmt.date(filing.period)}</td>
                <td className="px-3 py-2 text-text">
                  <About filing={filing} />
                </td>
                <td className="px-4 py-2 text-right">
                  <a
                    href={filing.url}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={fill(t("profile.openLabel"), { form: filing.form, filed: fmt.date(filing.filed) })}
                    className="inline-flex items-center gap-1 text-accent underline-offset-2 hover:underline"
                  >
                    {t("profile.open")}
                    <ExternalLink aria-hidden className="size-3.5" />
                  </a>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Filings({ profile }: { profile: Profile }) {
  const { t } = useI18n();
  const [filter, setFilter] = useState<FilingFilter>("all");
  const [everything, setEverything] = useState(false);
  const counts = useMemo(() => filterCounts(profile.filings), [profile.filings]);
  const kept = useMemo(() => filterFilings(profile.filings, filter), [profile.filings, filter]);
  const shown = everything ? kept : kept.slice(0, FIRST_FILINGS);
  return (
    <section aria-label={t("profile.filings")} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[13px] font-semibold text-text">{t("profile.filings")}</h3>
        {profile.filings.length > 0 ? (
          <div className="max-w-full overflow-x-auto">
            <Segmented
              label={t("profile.filter")}
              value={filter}
              onChange={setFilter}
              options={FILING_FILTERS.map((value) => ({ value, label: fill(t(`profile.filter.${value}`), { n: counts[value] }) }))}
            />
          </div>
        ) : null}
      </div>
      {profile.filings.length === 0 ? (
        <p className="text-[13px] text-text-2">{t("profile.filingsNone")}</p>
      ) : shown.length === 0 ? (
        <p className="text-[13px] text-text-2">{t("profile.filingsNoneFiltered")}</p>
      ) : (
        <>
          <FilingsTable filings={shown} />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted">{t("profile.externalNote")}</p>
            {kept.length > FIRST_FILINGS ? (
              <Button variant="ghost" size="sm" aria-expanded={everything} onClick={() => setEverything((open) => !open)}>
                {everything ? t("profile.fewer") : fill(t("profile.all"), { n: kept.length })}
              </Button>
            ) : null}
          </div>
        </>
      )}
    </section>
  );
}

function ProfileBody({ profile }: { profile: Profile }) {
  const { t, fmt, locale } = useI18n();
  const report = lastReport(profile);
  const identifiers = identifierRows(profile.identifiers);
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="text-base font-semibold text-text">{profile.name}</h3>
        {profile.listings.map((listing) => (
          <Badge key={listing.symbol}>{listing.exchange ? `${listing.symbol} · ${listing.exchange}` : listing.symbol}</Badge>
        ))}
      </div>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
        <ClassFact label={t("profile.sector")} found={profile.sector} />
        <ClassFact label={t("profile.industry")} found={profile.industry} />
        <Fact label={t("profile.fiscalYearEnd")}>{fiscalYearEndText(profile.fiscal_year_end, locale)}</Fact>
        <Fact label={t("profile.domicile")}>{placeText(profile.domicile)}</Fact>
        <Fact label={t("profile.incorporation")}>{placeText(profile.incorporation)}</Fact>
        <Fact
          label={t("profile.lastReport")}
          detail={report ? undefined : t("profile.lastReportNoneDetail")}
        >
          {report
            ? fill(t("profile.lastReportValue"), { form: report.form, period: fmt.date(report.period), filed: fmt.date(report.filed) })
            : t("profile.lastReportNone")}
        </Fact>
        {profile.filer_category.length > 0 ? (
          <Fact label={t("profile.filerCategory")}>{profile.filer_category.join(" · ")}</Fact>
        ) : null}
        {identifiers.length > 0 ? (
          <Fact label={t("profile.identifiers")}>
            <span className="flex flex-col gap-0.5">
              {identifiers.map((row) => {
                const name = ["cik", "ein", "lei"].includes(row.register) ? t(`profile.register.${row.register}` as MessageKey) : row.register.toUpperCase();
                return (
                  <span key={row.register} className="tabular">
                    <span className="font-normal text-text-2">{name}:</span>{" "}
                    {row.url ? (
                      <a href={row.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent underline-offset-2 hover:underline">
                        {row.value}
                        <ExternalLink aria-hidden className="size-3.5" />
                      </a>
                    ) : (
                      row.value
                    )}
                  </span>
                );
              })}
            </span>
          </Fact>
        ) : null}
        {profile.former_names.length > 0 ? (
          <Fact label={t("profile.formerNames")}>
            <span className="flex flex-col gap-0.5">
              {profile.former_names.map((former) => (
                <span key={`${former.name}-${former.since}`}>
                  {former.name}{" "}
                  <span className="tabular text-xs font-normal text-muted">
                    {fill(t("profile.formerSpan"), { since: fmt.date(former.since), until: fmt.date(former.until) })}
                  </span>
                </span>
              ))}
            </span>
          </Fact>
        ) : null}
      </dl>
      <Filings profile={profile} />
      <p className="text-xs text-muted">
        <Link href={noteHref("issuer_profile")} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
          {t("profile.snapshot")}
        </Link>
      </p>
    </div>
  );
}

/** Who ``symbol``'s issuer is (a share, a fund or an ETF; an index or a coin has none). */
export function ProfileCard({ symbol }: { symbol: string }) {
  const { t, fmt } = useI18n();
  const query = useProfile(symbol);
  const data = query.data;
  return (
    <Card
      title={t("profile.title")}
      subtitle={data ? fill(t("profile.subtitle"), { provider: data.source.provider, day: fmt.date(data.source.retrieved_at) }) : t("profile.note")}
    >
      {query.isLoading ? (
        <Skeleton className="h-[260px]" />
      ) : query.isError && isNotFound(query.error) ? (
        <p className="text-[13px] text-text-2">{t("profile.none")}</p>
      ) : query.isError ? (
        <ProblemAlert error={query.error} onRetry={() => void query.refetch()} />
      ) : data ? (
        <Refreshing active={query.isFetching}>
          <ProfileBody profile={data} />
        </Refreshing>
      ) : null}
    </Card>
  );
}
