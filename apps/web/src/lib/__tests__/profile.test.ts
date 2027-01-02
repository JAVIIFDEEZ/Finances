import { describe, expect, it } from "vitest";

import {
  classText,
  filterCounts,
  filterFilings,
  fiscalYearEndText,
  formKind,
  identifierRows,
  isAmendment,
  isKnownItem,
  lastReport,
  ownDescription,
  placeText,
  registerUrl,
  type Filing,
  type Profile,
} from "@/lib/util/profile";

function filing(form: string, day: string): Filing {
  return {
    form,
    filed: day,
    accepted: `${day}T20:00:00Z`,
    period: null,
    accession: `0000000001-26-${day.replaceAll("-", "")}`,
    url: `https://example.com/${day}.htm`,
    description: "",
    items: [],
  };
}

function profile(filings: Filing[]): Profile {
  return {
    symbol: "SYN",
    name: "SYNTHETIC ISSUER",
    source: { provider: "synthetic", dataset: null, retrieved_at: "2026-12-18T00:00:00Z" },
    identifiers: {},
    sector: null,
    industry: null,
    fiscal_year_end: null,
    incorporation: null,
    domicile: null,
    filer_category: [],
    listings: [],
    former_names: [],
    filings,
  };
}

const FILINGS = [
  filing("8-K", "2026-12-01"),
  filing("10-Q/A", "2026-11-20"),
  filing("DEF 14A", "2026-11-10"),
  filing("10-K", "2026-11-03"),
  filing("SC 13G", "2026-10-01"),
];

describe("forms", () => {
  it("are read by purpose, amendments included", () => {
    expect(formKind("10-K")).toBe("annual");
    expect(formKind("20-F")).toBe("annual");
    expect(formKind("10-q/a")).toBe("quarterly");
    expect(formKind("6-K")).toBe("current");
    expect(formKind("DEF 14A")).toBe("proxy");
    expect(formKind("S-1/A")).toBe("registration");
    expect(formKind("NT 10-K")).toBe("late");
    expect(formKind("SC 13G")).toBeNull();
    expect(isAmendment("10-Q/A")).toBe(true);
    expect(isAmendment("10-Q")).toBe(false);
  });

  it("filter the filings in their order and count them", () => {
    expect(filterFilings(FILINGS, "all")).toHaveLength(5);
    expect(filterFilings(FILINGS, "reports").map((f) => f.form)).toEqual(["10-Q/A", "10-K"]);
    expect(filterFilings(FILINGS, "current").map((f) => f.form)).toEqual(["8-K"]);
    expect(filterFilings(FILINGS, "other").map((f) => f.form)).toEqual(["DEF 14A", "SC 13G"]);
    expect(filterCounts(FILINGS)).toEqual({ all: 5, reports: 2, current: 1, other: 2 });
  });

  it("give the latest report only among those listed", () => {
    expect(lastReport(profile(FILINGS))?.form).toBe("10-Q/A");
    expect(lastReport(profile([filing("6-K", "2026-12-01")]))).toBeNull();
  });

  it("keep only a description that says more than the form", () => {
    expect(ownDescription({ ...filing("6-K", "2026-12-01"), description: "FORM 6-K" })).toBeNull();
    expect(ownDescription({ ...filing("20-F", "2026-03-27"), description: "20-F" })).toBeNull();
    expect(ownDescription({ ...filing("10-K", "2026-11-03"), description: "  " })).toBeNull();
    expect(ownDescription({ ...filing("10-K", "2026-11-03"), description: "Annual report 2026" })).toBe("Annual report 2026");
  });

  it("name the items of a current report they know", () => {
    expect(isKnownItem("2.02")).toBe(true);
    expect(isKnownItem("6.04")).toBe(false);
  });
});

describe("places and classes", () => {
  it("read from the narrowest, skipping what is unknown", () => {
    expect(placeText({ country: "United States", region: "CA", city: "CUPERTINO" })).toBe("CUPERTINO, CA, United States");
    expect(placeText({ country: "Israel", region: null, city: null })).toBe("Israel");
    expect(placeText(null)).toBe("—");
    expect(classText({ scheme: "SIC", code: "3571", name: "Electronic Computers" })).toBe("Electronic Computers (3571)");
    expect(classText({ scheme: "yahoo", code: null, name: "Banks—Diversified" })).toBe("Banks—Diversified");
    expect(classText(undefined)).toBe("—");
  });

  it("say the day a fiscal year ends without a year", () => {
    expect(fiscalYearEndText("09-25", "en")).toBe("25 September");
    expect(fiscalYearEndText("12-31", "es")).toBe("31 de diciembre");
    expect(fiscalYearEndText("02-29", "en")).toBe("29 February");
    expect(fiscalYearEndText(null, "en")).toBe("—");
    expect(fiscalYearEndText("Sept", "en")).toBe("—");
  });
});

describe("identifiers", () => {
  it("link a CIK to EDGAR and nothing else", () => {
    expect(registerUrl("cik", "0000320193")).toBe("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193");
    expect(registerUrl("cik", "not a number")).toBeNull();
    expect(registerUrl("ein", "942404110")).toBeNull();
  });

  it("come in a fixed order", () => {
    const rows = identifierRows({ lei: "L", isin: "I", ein: "E", cik: "1" });
    expect(rows.map((row) => row.register)).toEqual(["cik", "ein", "lei", "isin"]);
    expect(rows[0]?.url).not.toBeNull();
  });
});
