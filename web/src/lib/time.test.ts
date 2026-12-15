import { describe, expect, it } from "vitest";
import { computeElapsedSeconds, formatDurationRange, formatElapsed, formatUsd } from "./time";

describe("time and formatting helpers", () => {
  it("computes elapsed seconds using server asOf reference cleanly", () => {
    expect(computeElapsedSeconds("2026-12-14T10:00:00Z", "2026-12-14T10:05:30Z")).toBe(330);
    expect(computeElapsedSeconds("2026-12-14T10:05:00Z", "2026-12-14T10:00:00Z")).toBe(0);
    expect(computeElapsedSeconds(null, "2026-12-14T10:00:00Z")).toBeNull();
  });

  it("formats elapsed durations and honest empirical estimate ranges", () => {
    expect(formatElapsed(42)).toBe("42s");
    expect(formatElapsed(330)).toBe("5m 30s");
    expect(formatElapsed(3900)).toBe("1h 5m");
    expect(formatElapsed(null)).toBe("—");
    expect(formatDurationRange(180, 420)).toBe("3–7 min");
  });

  it("distinguishes zero vs unpriced currency values", () => {
    expect(formatUsd(0)).toBe("$0.00");
    expect(formatUsd(12.5)).toBe("$12.50");
    expect(formatUsd(0.0042)).toBe("$0.0042");
    expect(formatUsd(null)).toBe("Unpriced");
  });
});
