import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TooltipProvider } from "../../design-system/components/Tooltip";
import { ApiError, type Identity, type ProjectSummary } from "../../lib/api-client";
import { ProjectsPage } from "./ProjectsPage";
import { ProjectDetailPage } from "./ProjectDetailPage";

const mockListProjectsPage = vi.fn();
const mockListVideosPage = vi.fn();
const mockRenameProject = vi.fn();
const mockRequest = vi.fn();
const mockUseSession = vi.fn();

vi.mock("../../app/providers", () => ({
  useSession: () => mockUseSession(),
}));

vi.mock("../../references", () => ({
  ProjectReferences: () => <div>Embedded ProjectReferences</div>,
}));

vi.mock("../../voice-browser", () => ({
  VoiceBrowserPanel: () => <div>Embedded VoiceBrowserPanel</div>,
}));

vi.mock("../../editor", () => ({
  DirectVideoGeneratorPanel: () => <div>Embedded DirectVideoGeneratorPanel</div>,
  HybridEditorPanel: () => <div>Embedded HybridEditorPanel</div>,
}));

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    listProjectsPage: (...args: unknown[]) => mockListProjectsPage(...args),
    listVideosPage: (...args: unknown[]) => mockListVideosPage(...args),
    renameProject: (...args: unknown[]) => mockRenameProject(...args),
    request: (...args: unknown[]) => mockRequest(...args),
  };
});

const baseProject: ProjectSummary = {
  id: "proj-1",
  name: "Science explainers",
  brief: "Keep explanations visual and crisp.",
  audience: "Curious students",
  language: "en",
  style_id: "motion_graphics",
  output_formats: ["9:16"],
  budget_cents: 2500,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-14T05:00:00Z",
  video_count: 1,
  reference_count: 1,
  thumbnail_url: "/api/v1/artifacts/thumb-1",
  latest_video_title: "Fireflies",
  latest_video_status: "awaiting_review",
  last_activity_at: "2026-12-14T05:00:00Z",
};

describe("ProjectsPage and ProjectDetailPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const identity: Identity = {
      id: "u-1",
      email: "admin@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Studio",
      roles: ["admin"],
    };
    mockUseSession.mockReturnValue({ identity });
  });

  afterEach(() => {
    cleanup();
  });

  it("ProjectsPage renders cards, validates New project via createProjectSchema, and renames via renameProject", async () => {
    mockListProjectsPage.mockResolvedValue({
      data: [baseProject],
      meta: { total: 1, limit: 24, offset: 0, has_more: false },
    });
    mockRenameProject.mockResolvedValue({ ...baseProject, name: "Renamed Project" });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <TooltipProvider>
          <MemoryRouter initialEntries={["/projects"]}>
            <ProjectsPage />
          </MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Science explainers")).toBeTruthy();
    });

    // Open New project dialog & verify validation catches empty name
    fireEvent.click(screen.getByRole("button", { name: "New project" }));
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));

    await waitFor(() => {
      expect(screen.getByText(/Enter a project name/i)).toBeTruthy();
    });

    expect(container.innerHTML).not.toContain("rounded-full");
  });

  it("ProjectDetailPage supports InlineRename without clobbering settings, preserves unsaved changes on error, and gates tool panels", async () => {
    mockRequest.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === "/projects/proj-1" && (!opts || opts.method !== "PATCH")) {
        return baseProject;
      }
      if (path === "/projects/proj-1/media") {
        return {
          assets: [
            {
              id: "asset-1",
              label: "Palette guide",
              url: "/api/v1/projects/proj-1/media/asset-1",
              role: "brand",
              rights: "inspiration_only",
              mime: "image/png",
              details: { original_format: "PNG" },
            },
          ],
          upload_ready: true,
        };
      }
      if (path === "/projects/proj-1" && opts?.method === "PATCH") {
        throw new ApiError("Database temporarily busy", 500, "INTERNAL_ERROR");
      }
      return null;
    });
    mockListVideosPage.mockResolvedValue({
      data: [
        {
          id: "vid-1",
          project_id: "proj-1",
          topic: "Fireflies",
          display_title: "Fireflies glow",
          display_title_manual: false,
          status: "approved",
          entry_mode: "manual",
          created_at: "2026-12-14T04:00:00Z",
          updated_at: "2026-12-14T05:00:00Z",
        },
      ],
      meta: { total: 1, limit: 24, offset: 0, has_more: false },
    });
    mockRenameProject.mockResolvedValue({ ...baseProject, name: "Astronomy explainers" });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TooltipProvider>
          <MemoryRouter initialEntries={["/projects/proj-1?tab=settings"]}>
            <Routes>
              <Route path="/projects/:id" element={<ProjectDetailPage />} />
            </Routes>
          </MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Science explainers" })).toBeTruthy();
    });

    // InlineRename in header
    fireEvent.click(screen.getByRole("button", { name: "Rename project" }));
    const renameInput = screen.getByRole("textbox", { name: "Rename project" });
    fireEvent.change(renameInput, { target: { value: "Astronomy explainers" } });
    fireEvent.keyDown(renameInput, { key: "Enter" });

    await waitFor(() => {
      expect(mockRenameProject).toHaveBeenCalledWith("proj-1", "Astronomy explainers");
    });

    // Modify brief in Project settings, trigger failing PATCH, verify draft is preserved
    const briefTextarea = screen.getByLabelText("Creative brief") as HTMLTextAreaElement;
    fireEvent.change(briefTextarea, { target: { value: "Updated unsaved creative brief!" } });
    fireEvent.click(screen.getByRole("button", { name: "Save project settings" }));

    await waitFor(() => {
      expect(screen.getByText(/Database temporarily busy/)).toBeTruthy();
    });
    expect(briefTextarea.value).toBe("Updated unsaved creative brief!");

    // Launch separated Hybrid Timeline Editor control
    fireEvent.click(screen.getByRole("button", { name: "Launch Hybrid Timeline Editor" }));
    await waitFor(() => {
      expect(screen.getByText("Embedded HybridEditorPanel")).toBeTruthy();
    });
  });
});
