import { describe, expect, it } from "vitest";

import {
  POLL_MS,
  attemptLabel,
  canCancel,
  canDelete,
  isFinished,
  isPaused,
  jobErrorKind,
  needsBackground,
  periodText,
  refetchEvery,
  retryHelps,
  runSeconds,
  secondsSince,
  statusTone,
  waitingForWorker,
} from "@/lib/util/jobs";

const NOW = new Date("2026-11-23T12:00:30Z");

describe("isFinished", () => {
  it("is true for the three last states only", () => {
    expect(["queued", "running"].map((s) => isFinished(s as never))).toEqual([false, false]);
    expect(["succeeded", "failed", "cancelled"].map((s) => isFinished(s as never))).toEqual([true, true, true]);
  });
});

describe("refetchEvery", () => {
  it("polls while any job has not finished, and stops after", () => {
    expect(refetchEvery([{ status: "succeeded" }, { status: "running" }])).toBe(POLL_MS);
    expect(refetchEvery([{ status: "succeeded" }, { status: "failed" }])).toBe(false);
    expect(refetchEvery([])).toBe(false);
    expect(refetchEvery(undefined)).toBe(false);
  });
});

describe("what can be done with a job", () => {
  it("cancels until it finishes, once", () => {
    expect(canCancel({ status: "queued", cancel_requested: false })).toBe(true);
    expect(canCancel({ status: "running", cancel_requested: true })).toBe(false);
    expect(canCancel({ status: "succeeded", cancel_requested: false })).toBe(false);
  });

  it("deletes only what has finished", () => {
    expect(canDelete({ status: "running" })).toBe(false);
    expect(canDelete({ status: "cancelled" })).toBe(true);
  });
});

describe("statusTone", () => {
  it("colours each state by what it means", () => {
    expect(["queued", "running", "succeeded", "failed", "cancelled"].map((s) => statusTone(s as never))).toEqual([
      "neutral",
      "accent",
      "good",
      "critical",
      "warning",
    ]);
  });
});

describe("timing", () => {
  it("counts seconds, never negative", () => {
    expect(secondsSince("2026-11-23T12:00:00Z", NOW)).toBe(30);
    expect(secondsSince("2026-11-23T12:01:00Z", NOW)).toBe(0);
  });

  it("suspects a missing worker only for a job queued a while", () => {
    expect(waitingForWorker({ status: "queued", created_at: "2026-11-23T12:00:00Z" }, null, NOW)).toBe(true);
    expect(waitingForWorker({ status: "queued", created_at: "2026-11-23T12:00:25Z" }, undefined, NOW)).toBe(false);
    expect(waitingForWorker({ status: "running", created_at: "2026-11-23T11:00:00Z" }, null, NOW)).toBe(false);
  });

  it("believes the API when it can count the workers", () => {
    const fresh = { status: "queued", created_at: "2026-11-23T12:00:29Z" } as const;
    const old = { status: "queued", created_at: "2026-11-23T11:00:00Z" } as const;

    expect(waitingForWorker(fresh, 0, NOW)).toBe(true); // nobody to take it: say so at once
    expect(waitingForWorker(old, 2, NOW)).toBe(false); // it waits its turn
    expect(waitingForWorker({ ...old, status: "running" }, 0, NOW)).toBe(false);
  });

  it("measures the run once finished", () => {
    expect(runSeconds({ started_at: "2026-11-23T12:00:00Z", finished_at: "2026-11-23T12:00:04.5Z" })).toBe(4.5);
    expect(runSeconds({ started_at: "2026-11-23T12:00:00Z", finished_at: null })).toBeNull();
    expect(runSeconds({ started_at: null, finished_at: "2026-11-23T12:00:00Z" })).toBeNull();
  });
});

describe("needsBackground", () => {
  it("sends past the request limit to the background", () => {
    expect(needsBackground(20_000)).toBe(false);
    expect(needsBackground(20_001)).toBe(true);
  });
});

describe("a job its worker stopped", () => {
  it("is paused only while it waits to start again", () => {
    expect(isPaused({ status: "queued", stage: "paused" })).toBe(true);
    expect(isPaused({ status: "queued", stage: null })).toBe(false);
    expect(isPaused({ status: "running", stage: "searching" })).toBe(false);
  });

  it("says that the time it shows is its last attempt's", () => {
    expect(attemptLabel({ attempts: 1 })).toBe("took");
    expect(attemptLabel({ attempts: 4 })).toBe("lastTook");
  });
});

describe("the advice of a failed job", () => {
  const uri = (kind: string) => `https://example.org/docs/guide/api.md#${kind}`;

  it("reads the kind from the problem's type", () => {
    expect(jobErrorKind(uri("job-interrupted"))).toBe("job-interrupted");
    expect(jobErrorKind("timeout")).toBe("timeout");
    expect(jobErrorKind(uri("something-new"))).toBe("internal-error");
  });

  it("offers to run it again only where that can end otherwise", () => {
    expect(retryHelps(uri("job-interrupted"))).toBe(true);
    expect(retryHelps(uri("data-unavailable"))).toBe(true);
    expect(retryHelps(uri("invalid-request"))).toBe(false);
    expect(retryHelps(uri("data-not-found"))).toBe(false);
  });
});

describe("periodText", () => {
  const words = { all: "All the history available", since: "Since {date}", until: "Until {date}" };
  const date = (iso: string) => iso.slice(0, 10);

  it("never shows a bare «… – …»", () => {
    expect(periodText(null, undefined, date, words)).toBe("All the history available");
    expect(periodText("2020-01-02", null, date, words)).toBe("Since 2020-01-02");
    expect(periodText(null, "2024-05-06", date, words)).toBe("Until 2024-05-06");
    expect(periodText("2020-01-02", "2024-05-06", date, words)).toBe("2020-01-02 – 2024-05-06");
  });
});
