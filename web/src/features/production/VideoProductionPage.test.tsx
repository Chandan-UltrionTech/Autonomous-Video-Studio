import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { JobProgressView } from "../../lib/api-client";
import { VideoProductionPage } from "./VideoProductionPage";

const mockRequest = vi.fn();
const mockGetJobProgress = vi.fn();
const mockSubscribeJobEvents = vi.fn();

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    request: (...args: unknown[]) => mockRequest(...args),
    getJobProgress: (...args: unknown[]) => mockGetJobProgress(...args),
    renameVideo: vi.fn(),
  };
});

vi.mock("../../lib/event-stream", () => ({
  subscribeJobEvents: (...args: unknown[]) => mockSubscribeJobEvents(...args),
}));

vi.mock("../../app/providers", () => ({
  useSession: () => ({
    identity: {
      id: "u1",
      email: "creator@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["producer"],
    },
  }),
}));

function renderProduction() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/videos/job-123"]}>
        <Routes>
          <Route path="/videos/:id" element={<VideoProductionPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("VideoProductionPage truthful progress display", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSubscribeJobEvents.mockImplementation((opts: { onStatusChange?: (c: boolean, at: string | null) => void }) => {
      opts.onStatusChange?.(false, null);
      return () => {};
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("never fabricates progress percentages or ETAs when units and estimate are null, and separates worker health from stream loss", async () => {
    const progressNull: JobProgressView = {
      job_id: "job-123",
      presentation_phase: "generating",
      status: "active",
      current_task: {
        code: "generating:coder",
        title: "Creating video visuals",
        explanation: "Authoring scene animation code.",
        started_at: "2026-12-14T10:00:00Z",
      },
      last_meaningful_event: {
        id: "ev-5",
        title: "Script validated",
        summary: "Passed scene and narration validation.",
        occurred_at: "2026-12-14T10:01:00Z",
      },
      worker: {
        healthy: true,
        last_heartbeat_at: "2026-12-14T10:05:45Z",
        source: "resource_lease",
      },
      queue: { position: null, sampled_at: "2026-12-14T10:06:00Z" },
      units: null,
      elapsed_seconds: 360,
      estimate: null,
      action_required: null,
      as_of: "2026-12-14T10:06:00Z",
    };

    mockRequest.mockImplementation(async (path: string) => {
      if (path === "/videos/job-123") {
        return {
          id: "job-123",
          topic: "Quantum magnets",
          display_title: "Quantum Magnets Explained",
          display_title_manual: true,
          status: "generating",
          entry_mode: "manual",
          created_at: "2026-12-14T10:00:00Z",
          updated_at: "2026-12-14T10:05:45Z",
          progress: progressNull,
          versions: [],
          reviews: [],
          usage: [],
        };
      }
      if (path === "/videos/job-123/events") return [];
      return {};
    });
    mockGetJobProgress.mockResolvedValue(progressNull);

    const { container } = renderProduction();

    await waitFor(() => {
      expect(screen.getByText("Quantum Magnets Explained")).toBeTruthy();
    });

    // No fabricated percentage progressbar
    expect(screen.queryByRole("progressbar")).toBeNull();
    // Transparent disclosure why ETA is omitted
    expect(screen.getByText(/Estimated finish time is omitted until at least 5 comparable workspace runs finish/i)).toBeTruthy();
    // Long-wait honest copy visible after 6m
    expect(screen.getByText(/Still processing this step/i)).toBeTruthy();
    // Separates active worker heartbeat from disconnected stream
    expect(screen.getByText("Active heartbeat")).toBeTruthy();
    expect(screen.getByText("Reconnecting (polling backup)")).toBeTruthy();
    expect(container.innerHTML).not.toContain("rounded-full");
  });

  it("renders real measured unit progress and empirical range when backend supplies both", async () => {
    const progressWithUnits: JobProgressView = {
      job_id: "job-123",
      presentation_phase: "rendering",
      status: "active",
      current_task: {
        code: "rendering",
        title: "Rendering video frames",
        explanation: "Compiling authored scenes.",
        started_at: "2026-12-14T10:02:00Z",
      },
      last_meaningful_event: {
        id: "ev-8",
        title: "Rendered scene 3",
        summary: "Scene 3 passed encode check.",
        occurred_at: "2026-12-14T10:04:00Z",
      },
      worker: {
        healthy: true,
        last_heartbeat_at: "2026-12-14T10:04:10Z",
        source: "resource_lease",
      },
      queue: { position: null, sampled_at: "2026-12-14T10:04:10Z" },
      units: { completed: 3, total: 5, label: "scenes rendered" },
      elapsed_seconds: 250,
      estimate: { min_seconds: 240, max_seconds: 420, sample_count: 8, confidence: "medium" },
      action_required: null,
      as_of: "2026-12-14T10:04:15Z",
    };

    mockRequest.mockImplementation(async (path: string) => {
      if (path === "/videos/job-123") {
        return {
          id: "job-123",
          topic: "Quantum magnets",
          display_title: "Quantum Magnets Explained",
          display_title_manual: true,
          status: "rendering",
          entry_mode: "manual",
          created_at: "2026-12-14T10:00:05Z",
          updated_at: "2026-12-14T10:04:10Z",
          progress: progressWithUnits,
          versions: [],
          reviews: [],
          usage: [],
        };
      }
      if (path === "/videos/job-123/events") return [];
      return {};
    });
    mockGetJobProgress.mockResolvedValue(progressWithUnits);

    renderProduction();

    await waitFor(() => {
      expect(screen.getByRole("progressbar")).toBeTruthy();
    });
    expect(screen.getByText("3 of 5 scenes rendered")).toBeTruthy();
    expect(screen.getByText(/4–7 min/)).toBeTruthy();
    expect(screen.getByText(/8 prior workspace videos/)).toBeTruthy();
  });
});
