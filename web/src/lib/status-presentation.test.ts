import { describe, expect, it } from "vitest";
import {
  presentProviderStatus,
  presentPublishingStatus,
  presentQuoteStatus,
  presentStyleLabel,
  presentVideoStatus,
} from "./status-presentation";

describe("status-presentation", () => {
  const knownStatuses = [
    "queued",
    "discovering",
    "researching",
    "scripting",
    "spec_validation",
    "awaiting_plan_review",
    "generating",
    "rendering",
    "qa",
    "awaiting_review",
    "revision_requested",
    "approved",
    "scheduled",
    "publishing",
    "published",
    "blocked_external",
    "blocked",
    "rejected",
    "failed",
    "cancellation_requested",
    "canceled",
  ];

  it("maps every backend video state to clear creator-facing labels without raw snake_case", () => {
    for (const raw of knownStatuses) {
      const pres = presentVideoStatus(raw);
      expect(pres.label).not.toMatch(/_/);
      expect(pres.label.length).toBeGreaterThan(2);
      expect(pres.nextActionLabel.length).toBeGreaterThan(2);
    }
    expect(presentVideoStatus("approved").label).toBe("Approved — not published");
    expect(presentVideoStatus("awaiting_plan_review").label).toBe("Script ready for review");
    expect(presentVideoStatus("blocked_external").intent).toBe("attention");
  });

  it("falls back safely on null or unknown states instead of showing raw strings", () => {
    expect(presentVideoStatus(null).label).toBe("Status unavailable");
    expect(presentVideoStatus("weird_internal_flag_99").label).toBe("Status unavailable");
  });

  it("distinguishes provider, publishing, and quote domain statuses cleanly", () => {
    expect(presentProviderStatus("untested").label).toBe("Connected — not tested");
    expect(presentProviderStatus("ready").label).toBe("Verified");
    expect(presentPublishingStatus("accepted_pending").intent).toBe("info");
    expect(presentQuoteStatus("stale").intent).toBe("attention");
    expect(presentStyleLabel("mascot")).toBe("2D Character & Mascot");
  });
});
