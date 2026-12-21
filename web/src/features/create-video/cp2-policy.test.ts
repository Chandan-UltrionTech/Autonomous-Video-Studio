import { describe, expect, it } from "vitest";
import { buildCreateVideoPayload, createInitialFormState } from "./types";

describe("Creative Production 2.0 execution policy", () => {
  it("stays on the legacy graph by default", () => {
    const state = { ...createInitialFormState(), topic: "Lake Magadi", productionMode: "custom" as never };
    const execution = buildCreateVideoPayload(state).execution as Record<string, unknown> | undefined;
    expect(execution?.graph_version).toBeUndefined();
  });

  it("sends a versioned CP2 policy when enabled", () => {
    const base = createInitialFormState();
    const state = {
      ...base, topic: "Lake Magadi", productionMode: "custom" as never, workflowEngine: "langgraph_v1" as never,
      creativeProduction2: true, creativeMode: "director" as const, qualityPreset: "studio" as const,
      conceptCount: 4, maxTurns: 10,
    };
    const execution = buildCreateVideoPayload(state).execution as Record<string, unknown>;
    expect(execution).toMatchObject({ graph_version: "3.0.0", mode: "director", quality_preset: "studio", concepts: 4, max_turns: 10 });
    const fast = buildCreateVideoPayload({ ...state, qualityPreset: "fast" }).execution as Record<string, unknown>;
    expect(fast.concepts).toBe(1);
    expect(execution.av_evaluator).toBeUndefined();
    expect(execution.required_runtime).toBeUndefined();
    expect(buildCreateVideoPayload({ ...state, requiredRuntime: "manim" }).execution?.required_runtime).toBe("manim");
    const reviewed = buildCreateVideoPayload({ ...state, nativeReview: true }).execution;
    expect(reviewed?.av_evaluator).toEqual({
      provider: "gemini", model: "gemini-3.5-flash-lite", authorized: true,
    });
  });
});
