import { describe, expect, it } from "vitest";

import { searchTrials } from "@/lib/util/laboratory";

describe("searchTrials", () => {
  it("adds the earlier searches of the market to the search's own trials", () => {
    expect(searchTrials({ tried: 180, prior_tried: 2_000, deflated_by: 2_180 })).toEqual({
      tried: 180,
      prior: 2_000,
      deflatedBy: 2_180,
    });
  });

  it("reads a result kept before the registry as deflated by its own trials", () => {
    expect(searchTrials({ tried: 180 })).toEqual({ tried: 180, prior: 0, deflatedBy: 180 });
  });
});
