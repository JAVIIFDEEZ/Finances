/**
 * The issuer behind an instrument (ADR-0086): who it is, where, and what it filed. A
 * snapshot of its source: only the former names and the filings carry their dates.
 */

import type { Schemas } from "@/lib/api/client";
import type { Locale } from "@/lib/i18n/messages";

export type Profile = Schemas["ProfileOut"];
export type Filing = Schemas["FilingOut"];
export type Domicile = Schemas["DomicileOut"];
export type Classification = Schemas["ClassificationOut"];

/** What a form is for: the reports, the news, the votes, the offerings and the delays. */
export const FORM_KINDS = ["annual", "quarterly", "current", "proxy", "registration", "late"] as const;
export type FormKind = (typeof FORM_KINDS)[number];

const KIND_OF: Readonly<Record<string, FormKind>> = {
  "10-K": "annual",
  "10-KT": "annual",
  "20-F": "annual",
  "40-F": "annual",
  "10-Q": "quarterly",
  "10-QT": "quarterly",
  "8-K": "current",
  "6-K": "current",
  "DEF 14A": "proxy",
  DEFA14A: "proxy",
  "PRE 14A": "proxy",
  "S-1": "registration",
  "F-1": "registration",
  "S-4": "registration",
  "F-4": "registration",
  "10-12B": "registration",
  "10-12G": "registration",
  "NT 10-K": "late",
  "NT 10-Q": "late",
  "NT 20-F": "late",
};

/** Whether a form amends an earlier filing (``10-K/A``). */
export function isAmendment(form: string): boolean {
  return form.toUpperCase().endsWith("/A");
}

/** What ``form`` is for, amendments included, or ``null`` for a form we do not list. */
export function formKind(form: string): FormKind | null {
  const base = form.toUpperCase().replace(/\/A$/, "");
  return KIND_OF[base] ?? null;
}

/** The filters of the filings table: all of them, or the forms of one purpose. */
export const FILING_FILTERS = ["all", "reports", "current", "other"] as const;
export type FilingFilter = (typeof FILING_FILTERS)[number];

/** The filings a filter keeps, in their order (the newest first). */
export function filterFilings(filings: readonly Filing[], filter: FilingFilter): Filing[] {
  return filings.filter((filing) => {
    const kind = formKind(filing.form);
    if (filter === "all") return true;
    if (filter === "reports") return kind === "annual" || kind === "quarterly";
    if (filter === "current") return kind === "current";
    return kind !== "annual" && kind !== "quarterly" && kind !== "current";
  });
}

/** How many filings each filter keeps, to say so beside its name. */
export function filterCounts(filings: readonly Filing[]): Record<FilingFilter, number> {
  return Object.fromEntries(FILING_FILTERS.map((filter) => [filter, filterFilings(filings, filter).length])) as Record<FilingFilter, number>;
}

/**
 * The latest annual or quarterly report among the listed filings, or ``null``. Only among
 * them: a foreign issuer files many current reports between two annual ones.
 */
export function lastReport(profile: Profile): Filing | null {
  return profile.filings.find((filing) => {
    const kind = formKind(filing.form);
    return kind === "annual" || kind === "quarterly";
  }) ?? null;
}

/**
 * What the issuer called a filing, or ``null`` when it only repeats the form (EDGAR often
 * says ``FORM 6-K`` of a 6-K).
 */
export function ownDescription(filing: Filing): string | null {
  const text = filing.description.trim();
  const said = text.toUpperCase().replace(/^FORM\s+/, "");
  return text === "" || said === filing.form.toUpperCase() ? null : text;
}

/** How many filings the table shows before it is asked for all of them. */
export const FIRST_FILINGS = 10;

/** The items of a current report (8-K) with a name of their own; the rest show their number. */
export const KNOWN_ITEMS = [
  "1.01",
  "1.02",
  "1.03",
  "1.05",
  "2.01",
  "2.02",
  "2.03",
  "2.05",
  "2.06",
  "3.01",
  "3.02",
  "3.03",
  "4.01",
  "4.02",
  "5.01",
  "5.02",
  "5.03",
  "5.07",
  "7.01",
  "8.01",
  "9.01",
] as const;
export type KnownItem = (typeof KNOWN_ITEMS)[number];

/** Whether an item has a name of its own (``2.02`` results; ``6.04`` does not). */
export function isKnownItem(item: string): item is KnownItem {
  return (KNOWN_ITEMS as readonly string[]).includes(item);
}

/** A place, from the narrowest: ``Cupertino, CA, United States``; ``—`` when unknown. */
export function placeText(place: Domicile | null | undefined): string {
  if (!place) return "—";
  return [place.city, place.region, place.country].filter((part): part is string => Boolean(part)).join(", ");
}

/** A class with its code when it has one: ``Electronic Computers (3571)``. */
export function classText(found: Classification | null | undefined): string {
  if (!found) return "—";
  return found.code ? `${found.name} (${found.code})` : found.name;
}

const TAGS: Record<Locale, string> = { es: "es-ES", en: "en-GB" };

/** The day a fiscal year ends, without a year (``25 September``); ``—`` when unknown. */
export function fiscalYearEndText(value: string | null | undefined, locale: Locale): string {
  const match = value ? /^(\d{2})-(\d{2})$/.exec(value) : null;
  if (!match) return "—";
  // A leap year, so 29 February reads as itself.
  const day = new Date(Date.UTC(2024, Number(match[1]) - 1, Number(match[2]), 12));
  return new Intl.DateTimeFormat(TAGS[locale], { day: "numeric", month: "long", timeZone: "UTC" }).format(day);
}

/** The registers we can link to: EDGAR's page of a CIK. */
export function registerUrl(register: string, value: string): string | null {
  if (register === "cik" && /^\d{1,10}$/.test(value)) {
    return `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${value}`;
  }
  return null;
}

/** The registers in a fixed order (CIK, then EIN, then LEI, then the rest by name). */
export function identifierRows(identifiers: Readonly<Record<string, string>>): { register: string; value: string; url: string | null }[] {
  const order = ["cik", "ein", "lei"];
  const rank = (key: string) => {
    const at = order.indexOf(key);
    return at === -1 ? order.length : at;
  };
  return Object.entries(identifiers)
    .sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
    .map(([register, value]) => ({ register, value, url: registerUrl(register, value) }));
}
