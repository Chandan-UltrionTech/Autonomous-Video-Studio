import { describe, expect, it } from "vitest";
import { buildCreateVideoPayload, createInitialFormState } from "./types";

describe("production profile duration preservation", () => {
  it("preserves user-entered duration without silently clamping to 180", () => {
    const state = {
      ...createInitialFormState(),
      topic: "L1 long video draft",
      aspectRatio: "16:9" as const,
      targetDurationSeconds: 390,
    };
    const payload = buildCreateVideoPayload(state);
    expect(payload.target_duration_seconds).toBe(390);
    expect(payload.aspect_ratio).toBe("16:9");
  });

  it("preserves out-of-range values so server validation rejects instead of truncating", () => {
    const state = {
      ...createInitialFormState(),
      topic: "Invalid draft duration",
      targetDurationSeconds: 210,
    };
    const payload = buildCreateVideoPayload(state);
    expect(payload.target_duration_seconds).toBe(210);
  });
});

it("keeps the bank revision in both quote and job payloads", () => {
  const productionProfile = { version: "1.0.0" as const, kind: "long" as const, editorial_revision: "L1-r2" };
  const state = { ...createInitialFormState(), topic: "L1", aspectRatio: "16:9" as const,
    targetDurationSeconds: 390, productionProfile };
  expect(buildCreateVideoPayload(state).execution).toMatchObject({
    workflow_engine: "langgraph_v1", graph_version: "3.0.0", required_runtime: "web_canvas",
  });
  expect(buildCreateVideoPayload({...state, creativeProduction2: false, requiredRuntime: "auto"})
    .execution?.required_runtime).toBe("web_canvas");
  expect(buildCreateVideoPayload({...state, requiredRuntime: "manim", sceneParallel: true}).execution)
    .toMatchObject({required_runtime: "manim", scene_parallel: false});
  expect(buildCreateVideoPayload(state).production_profile).toEqual(productionProfile);
  expect(buildCreateVideoPayload(state, {quoteId:"fixture", quoteHash:"a".repeat(64)}).production_profile).toEqual(productionProfile);
});

it("keeps a cleared recording on the sequential Graph 3 compositor", () => {
  const state = { ...createInitialFormState(), topic: "S25", sceneParallel: true,
    productionMode: "customize" as const, productionProfile: {
      kind: "short" as const, version: "1.0.0" as const, cleared_asset_hashes: ["a".repeat(64)]
    } };
  expect(buildCreateVideoPayload(state).execution).toMatchObject({
    workflow_engine: "langgraph_v1", graph_version: "3.0.0", scene_parallel: false,
  });
});
