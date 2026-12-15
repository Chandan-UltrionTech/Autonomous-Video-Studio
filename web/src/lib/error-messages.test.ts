import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import { presentError } from "./error-messages";

describe("presentError", () => {
  it("translates known ApiError codes into creator-friendly explanation and action", () => {
    const err = new ApiError("Your video plan has missing scenes.", 422, "SPEC_INVALID", "req-91");
    const pres = presentError(err);
    expect(pres.humanTitle).toBe("The video plan needs a correction");
    expect(pres.explanation).toContain("missing scenes");
    expect(pres.supportCode).toBe("SPEC_INVALID");
    expect(pres.requestId).toBe("req-91");
  });

  it("handles TypeError network failures safely without leaking internals", () => {
    const pres = presentError(new TypeError("Failed to fetch"));
    expect(pres.code).toBe("NETWORK_ERROR");
    expect(pres.humanTitle).toBe("Cannot reach studio server");
  });

  it("handles server-supplied error presentation objects", () => {
    const pres = presentError({
      code: "QUOTE_STALE",
      human_title: "Cost quote expired",
      explanation: "Options changed.",
      next_action: "Recalculate",
      severity: "attention",
      support_code: "QUOTE_STALE",
    });
    expect(pres.humanTitle).toBe("Cost quote expired");
    expect(pres.severity).toBe("attention");
  });

  it("translates INTERNAL_ERROR and TRANSIENT_DB_LOCK consistently", () => {
    const internal = presentError({ code: "INTERNAL_ERROR", message: "The worker hit an unexpected checkpoint error." });
    expect(internal.humanTitle).toBe("Creation stopped on an error");
    expect(internal.supportCode).toBe("INTERNAL_ERROR");
    expect(internal.severity).toBe("danger");

    const lock = presentError({ code: "TRANSIENT_DB_LOCK", message: "Database temporarily busy." });
    expect(lock.humanTitle).toBe("Temporary storage lock encountered");
    expect(lock.severity).toBe("attention");
  });
});
