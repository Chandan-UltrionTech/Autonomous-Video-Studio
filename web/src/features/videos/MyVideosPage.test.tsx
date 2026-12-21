import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { TooltipProvider } from "../../design-system/components/Tooltip";
import type { Identity, VideoSummary } from "../../lib/api-client";
import { MyVideosPage } from "./MyVideosPage";

const mockListVideosPage = vi.fn();
const mockRenameVideo = vi.fn();
const mockUseSession = vi.fn();

vi.mock("../../app/providers", () => ({
  useSession: () => mockUseSession(),
}));

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    listVideosPage: (...args: unknown[]) => mockListVideosPage(...args),
    renameVideo: (...args: unknown[]) => mockRenameVideo(...args),
  };
});

function renderVideos(initialEntry = "/videos") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[initialEntry]}>
          <MyVideosPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

const sampleVideos: VideoSummary[] = [
  {
    id: "v-1",
    project_id: "p-1",
    project_name: "Physics",
    topic: "Superconductors",
    display_title: "Superconductors explained",
    display_title_manual: false,
    status: "awaiting_review",
    entry_mode: "manual",
    created_at: "2026-12-14T01:00:00Z",
    updated_at: "2026-12-14T05:00:00Z",
    aspect_ratio: "9:16",
    duration_seconds: 42,
    thumbnail_url: "/api/v1/artifacts/t-1",
  },
  {
    id: "v-2",
    project_id: null,
    project_name: null,
    topic: "Deep ocean vents",
    display_title: "Hydrothermal vents",
    display_title_manual: true,
    status: "generating",
    entry_mode: "manual",
    created_at: "2026-12-14T02:00:00Z",
    updated_at: "2026-12-14T05:30:00Z",
    aspect_ratio: "16:9",
    duration_seconds: 60,
    thumbnail_url: null,
  },
];

describe("MyVideosPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const identity: Identity = {
      id: "u-1",
      email: "creator@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Studio",
      roles: ["producer"],
    };
    mockUseSession.mockReturnValue({ identity });
  });

  afterEach(() => {
    cleanup();
  });

  it("renders grid and list views with react-table and honest pagination when total is null", async () => {
    mockListVideosPage.mockResolvedValue({
      data: sampleVideos,
      meta: { total: null, limit: 24, offset: 0, has_more: true },
    });

    const { container } = renderVideos("/videos");

    await waitFor(() => {
      expect(screen.getByText("Superconductors explained")).toBeTruthy();
    });

    // Pagination range without inventing total
    expect(screen.getByText(/1 to 2/)).toBeTruthy();
    expect(screen.queryByText(/of 2/)).toBeNull();

    // Switch to List view
    fireEvent.click(screen.getByRole("button", { name: "List view" }));

    await waitFor(() => {
      expect(screen.getByRole("table")).toBeTruthy();
    });

    expect(screen.getByText("Physics")).toBeTruthy();
    expect(screen.getByText("Standalone")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Review" })).toBeTruthy();
    expect(container.innerHTML).not.toContain("rounded-full");
  });

  it("debounces search input by 250ms and differentiates filtered vs unfiltered empty state", async () => {
    mockListVideosPage.mockResolvedValue({
      data: [],
      meta: { total: 0, limit: 24, offset: 0, has_more: false },
    });

    renderVideos("/videos");

    await waitFor(() => {
      expect(screen.getByText("No videos created yet")).toBeTruthy();
    });

    const searchInput = screen.getByRole("searchbox", { name: "Search videos" });
    fireEvent.change(searchInput, { target: { value: "quantum" } });

    // Before 250ms, should not have triggered q="quantum"
    expect(
      mockListVideosPage.mock.calls.some((call) => call[0]?.q === "quantum")
    ).toBe(false);

    await waitFor(
      () => {
        expect(
          mockListVideosPage.mock.calls.some((call) => call[0]?.q === "quantum")
        ).toBe(true);
      },
      { timeout: 1000 }
    );

    await waitFor(() => {
      expect(screen.getByText("No videos match this filter")).toBeTruthy();
    });
  });
});
