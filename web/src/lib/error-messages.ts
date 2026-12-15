import { ApiError } from "../api";
import type { StatusIntent } from "./status-presentation";

export interface ErrorPresentation {
  code: string;
  humanTitle: string;
  explanation: string;
  nextAction: string;
  severity: Extract<StatusIntent, "attention" | "danger" | "info">;
  supportCode: string;
  requestId?: string | null;
}

const TAXONOMY: Record<string, Omit<ErrorPresentation, "code" | "supportCode" | "requestId">> = {
  AUTH_REQUIRED: {
    humanTitle: "Provider credentials need attention",
    explanation: "The selected AI service is not connected or its credentials were rejected.",
    nextAction: "Open Connections to add or test the provider credentials.",
    severity: "attention",
  },
  API_PERMISSION_DENIED: {
    humanTitle: "Provider account lacks permission",
    explanation: "Your API key connected, but this model or capability is not enabled on the account.",
    nextAction: "Check account permissions in Connections or switch models.",
    severity: "attention",
  },
  PAYMENT_REQUIRED: {
    humanTitle: "Provider billing limit reached",
    explanation: "The connected external AI account reported insufficient balance or credits.",
    nextAction: "Top up billing on the provider account or pick another provider.",
    severity: "attention",
  },
  QUOTA_EXCEEDED: {
    humanTitle: "Workspace daily spending limit reached",
    explanation: "Creating or continuing this video would exceed your workspace daily spend cap.",
    nextAction: "Wait for the daily window or adjust workspace spending limits in Settings.",
    severity: "attention",
  },
  PROJECT_BUDGET_EXCEEDED: {
    humanTitle: "Project budget limit reached",
    explanation: "Adding this video exceeds the budget reservation configured for this project.",
    nextAction: "Lower the job ceiling or increase the project budget in Project settings.",
    severity: "attention",
  },
  REMOTE_SESSION_BUDGET_EXCEEDED: {
    humanTitle: "Coding session paused at spending cap",
    explanation: "The video coding session reached its authorized session cap and saved a checkpoint.",
    nextAction: "Authorize additional spend on this video to continue from the saved state.",
    severity: "attention",
  },
  PROVIDER_SPEND_LIMIT_EXCEEDED: {
    humanTitle: "Provider spend limit reached",
    explanation: "The external AI provider paused execution at its account spend ceiling.",
    nextAction: "Check your external provider spend cap before retrying.",
    severity: "attention",
  },
  PROVIDER_USAGE_LIMIT_EXCEEDED: {
    humanTitle: "Provider rate or usage limit reached",
    explanation: "The AI provider temporarily throttled requests for this account.",
    nextAction: "Wait briefly for the provider window to reset, then retry safely.",
    severity: "attention",
  },
  SPEC_INVALID: {
    humanTitle: "The video plan needs a correction",
    explanation: "The AI research or script step returned an incomplete plan that failed safety checks.",
    nextAction: "Retry this step or adjust your topic and creative brief.",
    severity: "danger",
  },
  RUNTIME_NOT_READY: {
    humanTitle: "Video renderer is unavailable",
    explanation: "The isolated video rendering runtime is offline or missing required browser/media tools.",
    nextAction: "Inspect runtime health in Settings -> Advanced diagnostics.",
    severity: "attention",
  },
  QUOTE_STALE: {
    humanTitle: "Cost quote expired",
    explanation: "Your cost quote expired or does not match the current workflow configuration.",
    nextAction: "Recalculate your cost quote before submitting.",
    severity: "attention",
  },
  QUOTE_PLAN_MISMATCH: {
    humanTitle: "Cost quote no longer matches settings",
    explanation: "You changed production options after calculating the quote.",
    nextAction: "Calculate and authorize a fresh cost quote for your current setup.",
    severity: "attention",
  },
  QUOTE_AMOUNT_MISMATCH: {
    humanTitle: "Spending limit changed after quote",
    explanation: "The authorized spending ceiling differs from the approved quote.",
    nextAction: "Recalculate your quote so the ceiling matches.",
    severity: "attention",
  },
  APPROVAL_REQUIRED: {
    humanTitle: "Human review required before publishing",
    explanation: "An authorized reviewer must approve this exact video version and release settings.",
    nextAction: "Open Needs review to inspect and approve this version.",
    severity: "attention",
  },
  APPROVAL_STALE: {
    humanTitle: "Previous approval is no longer current",
    explanation: "Video files, captions, title, or destination changed since the last approval.",
    nextAction: "Re-approve the updated version before publishing.",
    severity: "attention",
  },
  PUBLISH_ACCOUNT_INVALID: {
    humanTitle: "Publishing account needs reconnection",
    explanation: "The selected destination channel is disconnected or lacks publish permissions.",
    nextAction: "Reconnect the account in Publishing.",
    severity: "attention",
  },
  POLICY_BLOCKED: {
    humanTitle: "Blocked by quality or rights check",
    explanation: "This video version has an unresolved safety, media QA, or reference rights issue.",
    nextAction: "Review quality warnings in Needs review or request a revision.",
    severity: "danger",
  },
  DRAFT_EXPIRED: {
    humanTitle: "Reference draft session expired",
    explanation: "Your temporary reference upload draft passed its retention window.",
    nextAction: "Start a fresh draft upload session before attaching files.",
    severity: "attention",
  },
  REFERENCE_IN_USE: {
    humanTitle: "Reference is attached to a video",
    explanation: "Files already attached to queued or completed productions are locked for provenance.",
    nextAction: "Upload a replacement reference instead of deleting this one.",
    severity: "attention",
  },
  FORBIDDEN: {
    humanTitle: "Permission required",
    explanation: "Your workspace role does not allow this action.",
    nextAction: "Ask a workspace administrator for access if needed.",
    severity: "danger",
  },
  STUDIO_PAUSED: {
    humanTitle: "Workspace production is paused",
    explanation: "A workspace administrator paused new creations or external releases.",
    nextAction: "Check Settings to resume studio operations.",
    severity: "attention",
  },
  UNAUTHENTICATED: {
    humanTitle: "Sign in required",
    explanation: "Your session expired or was signed out.",
    nextAction: "Sign in again to continue.",
    severity: "attention",
  },
  NETWORK_ERROR: {
    humanTitle: "Cannot reach studio server",
    explanation: "The browser could not reach the server or lost its connection mid-request.",
    nextAction: "Check your connection and try again cleanly.",
    severity: "attention",
  },
  INVALID_REQUEST: {
    humanTitle: "Check the highlighted fields",
    explanation: "One or more values could not be accepted by the server.",
    nextAction: "Correct the flagged fields and submit again.",
    severity: "danger",
  },
  TRANSIENT_DB_LOCK: {
    humanTitle: "Temporary storage lock encountered",
    explanation: "The studio database was briefly busy and could not save this checkpoint.",
    nextAction: "The worker retries automatically, or you can try again cleanly.",
    severity: "attention",
  },
  STAGE_OUTPUT_INVALID: {
    humanTitle: "Stage output could not be validated",
    explanation: "A production checkpoint returned invalid or incomplete output.",
    nextAction: "Try again from the last safe checkpoint or inspect Technical details.",
    severity: "danger",
  },
  INTERNAL_ERROR: {
    humanTitle: "Creation stopped on an error",
    explanation: "The worker hit an unexpected checkpoint error.",
    nextAction: "Try again from the last safe checkpoint or inspect Technical details if you have operator access.",
    severity: "danger",
  },
};

/**
 * Translate any thrown API error, raw error object, or string into creator-safe
 * guidance while keeping support code and request ID accessible.
 */
export function presentError(err: unknown): ErrorPresentation {
  if (!err) {
    return {
      code: "UNKNOWN",
      humanTitle: "Action could not be completed",
      explanation: "An unexpected interruption occurred.",
      nextAction: "Refresh the page or try again.",
      severity: "danger",
      supportCode: "UNKNOWN",
    };
  }

  if (err instanceof ApiError) {
    const code = err.code ?? "ERROR";
    const known = TAXONOMY[code];
    if (known) {
      return {
        code,
        humanTitle: known.humanTitle,
        explanation: err.message || known.explanation,
        nextAction: known.nextAction,
        severity: known.severity,
        supportCode: code,
        requestId: err.requestId,
      };
    }
    return {
      code,
      humanTitle: err.status >= 500 ? "Studio service error" : "Could not complete request",
      explanation: err.message || "The request was not accepted by the server.",
      nextAction: err.status === 401 ? "Sign in again and retry." : "Review your inputs or inspect technical diagnostics.",
      severity: "danger",
      supportCode: code,
      requestId: err.requestId,
    };
  }

  if (err instanceof TypeError) {
    const net = TAXONOMY.NETWORK_ERROR;
    return {
      code: "NETWORK_ERROR",
      ...net,
      supportCode: "NETWORK_ERROR",
    };
  }

  if (typeof err === "object" && err !== null && !(err instanceof Error)) {
    const rec = err as Record<string, unknown>;
    const rawCode = typeof rec.code === "string" ? rec.code : "ERROR";
    const msg = typeof rec.message === "string" ? rec.message : "";
    if (typeof rec.human_title === "string" && typeof rec.explanation === "string") {
      return {
        code: rawCode,
        humanTitle: rec.human_title,
        explanation: rec.explanation,
        nextAction: typeof rec.next_action === "string" ? rec.next_action : "Review details and retry.",
        severity: rec.severity === "attention" || rec.severity === "info" ? rec.severity : "danger",
        supportCode: typeof rec.support_code === "string" ? rec.support_code : rawCode,
      };
    }
    const known = TAXONOMY[rawCode];
    if (known) {
      return {
        code: rawCode,
        humanTitle: known.humanTitle,
        explanation: msg || known.explanation,
        nextAction: known.nextAction,
        severity: known.severity,
        supportCode: rawCode,
      };
    }
    if (msg) {
      return {
        code: rawCode,
        humanTitle: "Creation interrupted",
        explanation: msg,
        nextAction: "Check the error summary and retry when ready.",
        severity: "danger",
        supportCode: rawCode,
      };
    }
  }

  const text = err instanceof Error ? err.message : String(err);
  return {
    code: "ERROR",
    humanTitle: "Something interrupted this action",
    explanation: text || "An unexpected issue prevented this step from finishing.",
    nextAction: "Review your inputs or retry.",
    severity: "danger",
    supportCode: "ERROR",
  };
}
