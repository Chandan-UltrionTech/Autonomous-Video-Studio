import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { TooltipProvider } from "../../design-system/components/Tooltip";
import type { HomeSummary, Identity } from "../../lib/api-client";
import { HomePage } from "./HomePage";

const mockGetHomeSummary = vi.fn();
const mockRenameVideo = vi.fn();
const mockUseSession = vi.fn();

vi.mock("../../app/providers", () => ({
  useSession: () => mockUseSession(),
}));

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    getHomeSummary: (...args: unknown[]) => mockGetHomeSummary(...args),
    renameVideo: (...args: unknown[]) => mockRenameVideo(...args),
  };
});

function renderHome() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <TooltipProvider>
        <MemoryRouter initialEntries={["/"]}>
          <HomePage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

const baseHome: HomeSummary = {
  counts: {
    creating: 2,
    needs_review: 3,
    needs_attention: 1,
    ready: 1,
    published: 4,
    total: 11,
  },
  status_counts: {
    generating: 2,
    awaiting_review: 2,
    awaiting_plan_review: 1,
    blocked_external: 1,
  },
  active_work: [
    {
      id: "vid-active",
      topic: "Orbital mechanics",
      display_title: "Orbital mechanics 101",
      display_title_manual: false,
      status: "generating",
      entry_mode: "manual",
      created_at: "2026-12-14T05:50:00Z",
      updated_at: "2026-12-14T06:00:00Z",
      last_event_summary: "Coding scene 2 of 4",
      last_event_at: "2026-12-14T06:00:00Z",
      project_name: "Physics series",
      thumbnail_url: null,
    },
  ],
  needs_action: [
    {
      id: "vid-approved",
      topic: "Approved topic",
      display_title: "Ready for release",
      display_title_manual: true,
      status: "approved",
      entry_mode: "manual",
      created_at: "2026-12-14T04:00:00Z",
      updated_at: "2026-12-14T05:30:00Z",
    },
    {
      id: "vid-blocked",
      topic: "Blocked topic",
      display_title: "Needs API quota",
      display_title_manual: true,
      status: "blocked_external",
      entry_mode: "manual",
      created_at: "2026-12-14T04:00:00Z",
      updated_at: "2026-12-14T05:40:00Z",
    },
    {
      id: "vid-final",
      topic: "Final review topic",
      display_title: "Check final cut",
      display_title_manual: true,
      status: "awaiting_review",
      entry_mode: "manual",
      created_at: "2026-12-14T04:00:00Z",
      updated_at: "2026-12-14T05:45:00Z",
    },
    {
      id: "vid-plan",
      topic: "Script review topic",
      display_title: "Approve scene script",
      display_title_manual: true,
      status: "awaiting_plan_review",
      entry_mode: "manual",
      created_at: "2026-12-14T04:00:00Z",
      updated_at: "2026-12-14T05:50:00Z",
    },
  ],
  recent_videos: [
    {
      id: "vid-recent-1",
      topic: "Solar sails",
      display_title: "How solar sails work",
      display_title_manual: false,
      status: "published",
      entry_mode: "manual",
      created_at: "2026-12-13T10:00:00Z",
      updated_at: "2026-12-13T11:00:00Z",
      thumbnail_url: "/api/v1/artifacts/thumb-1",
      aspect_ratio: "9:16",
      duration_seconds: 45,
      project_name: "Physics series",
    },
  ],
  recent_projects: [
    {
      id: "proj-1",
      name: "Physics series",
      brief: "Short visual explainers",
      audience: "Students",
      language: "en",
      style_id: "motion_graphics",
      output_formats: ["9:16"],
      budget_cents: 2500,
      created_at: "2026-12-10T10:00:00Z",
      video_count: 4,
      reference_count: 2,
      last_activity_at: "2026-12-14T06:00:00Z",
    },
  ],
  readiness: {
    can_create_videos: true,
    status_label: "Ready to create videos",
    summary: "Core pipeline ready.",
    checks: [
      {
        key: "research",
        label: "Research AI",
        required: true,
        status: "ready",
        provider_label: "OpenAI",
        detail: "Verified",
      },
      {
        key: "video_creation",
        label: "Video creation",
        required: true,
        status: "ready",
        provider_label: "OpenAI Agents",
        detail: "Verified",
      },
      {
        key: "renderer",
        label: "Video renderer",
        required: true,
        status: "ready",
        provider_label: "Isolated sandbox",
        detail: "Ready",
      },
      {
        key: "publishing",
        label: "Optional publishing",
        required: false,
        status: "optional_missing",
        provider_label: "Download MP4 ready",
        detail: "Optional",
      },
    ],
  },
  autopilot: {
    total_rules: 3,
    active_rules: 2,
    last_run_at: "2026-12-14T05:00:00Z",
  },
  spending_today: {
    amount_usd: 4.25,
    currency: "USD",
    basis: "provider_reported_and_observed",
    timezone: "UTC",
    date: "2026-12-14",
  },
  as_of: "2026-12-14T06:05:00Z",
};

describe("HomePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders studio overview, readiness without failing on optional publishing, urgency-sorted actions, and admin spend", async () => {
    const adminIdentity: Identity = {
      id: "u1",
      email: "admin@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["admin"],
    };
    mockUseSession.mockReturnValue({ identity: adminIdentity });
    mockGetHomeSummary.mockResolvedValue(baseHome);

    const { container } = renderHome();

    await waitFor(() => {
      expect(screen.getByText("Core studio ready")).toBeTruthy();
    });
    expect(screen.getByText("Research AI: Ready")).toBeTruthy();
    expect(screen.getByText("Video creation engine: Ready")).toBeTruthy();
    expect(screen.getAllByText(/Publishing channels optional/i).length).toBeGreaterThan(0);

    // 3 StatCard links
    const links = screen.getAllByRole("link");
    expect(links.some((l) => l.getAttribute("href") === "/videos?status_group=creating")).toBe(true);
    expect(links.some((l) => l.getAttribute("href") === "/review")).toBe(true);
    expect(links.some((l) => l.getAttribute("href") === "/videos?status_group=needs_attention")).toBe(true);

    // Admin spend visible
    expect(screen.getByText("Spending today")).toBeTruthy();
    expect(screen.getByText("$4.25")).toBeTruthy();

    // Needs your action ordered by urgency: Review script -> Review video -> Resolve issue -> Publish or download
    const needsActionSection = screen.getByText("Needs your action").closest("section")!;
    const actionText = needsActionSection.textContent ?? "";
    expect(actionText.indexOf("Approve scene script")).toBeLessThan(
      actionText.indexOf("Check final cut")
    );
    expect(actionText.indexOf("Check final cut")).toBeLessThan(
      actionText.indexOf("Needs API quota")
    );
    expect(actionText.indexOf("Needs API quota")).toBeLessThan(
      actionText.indexOf("Ready for release")
    );

    // Zero rounded-full pills
    expect(container.innerHTML).not.toContain("rounded-full");
  });

  it("strictly hides Spending today for non-admin users when spending_today is null", async () => {
    const producerIdentity: Identity = {
      id: "u2",
      email: "creator@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["producer"],
    };
    mockUseSession.mockReturnValue({ identity: producerIdentity });
    mockGetHomeSummary.mockResolvedValue({
      ...baseHome,
      spending_today: null,
    });

    renderHome();

    await waitFor(() => {
      expect(screen.getByText("Autopilot")).toBeTruthy();
    });

    expect(screen.queryByText("Spending today")).toBeNull();
  });
});
