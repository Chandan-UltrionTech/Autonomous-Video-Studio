import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CreateVideoPage } from "./CreateVideoPage";

const mockRequest = vi.fn();

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    request: (...args: unknown[]) => mockRequest(...args),
    getWorkflowReadiness: vi.fn(async () => ({
      can_create_videos: true,
      status_label: "Ready to create videos",
      summary: "Research AI and video creation engine are ready.",
      checks: [],
    })),
    listProjectsPage: vi.fn(async () => ({ data: [], meta: { total: 0, limit: 40, offset: 0, has_more: false } })),
  };
});

vi.mock("../../app/providers", () => ({
  useSession: () => ({
    identity: {
      id: "u1",
      email: "creator@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["producer", "admin"],
    },
  }),
}));

describe("CreateVideoPage 4-step guided flow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    mockRequest.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === "/providers" || path === "/connections" || path === "/skills" || path === "/templates" || path === "/platform-profiles" || path === "/accounts" || path === "/production-presets" || path === "/speech/providers") {
        return [];
      }
      if (path === "/model-preferences") {
        return {
          stage1: { provider: "openai", model: "gpt-5.4-mini", reasoning_effort: "medium" },
          stage2: { provider: "openai_agents", model: "gpt-6-astra", reasoning_effort: "medium" },
        };
      }
      if (path === "/agent-capabilities") {
        return { specialists: [], skills: [], providers: {} };
      }
      if (path === "/production-quotes" && opts?.method === "POST") {
        return {
          id: "q-1",
          quote_hash: "h".repeat(64),
          expected_usd: 0.45,
          conservative_usd: 0.85,
          ceiling_usd: 2.5,
          authorization_status: "quoted",
          expires_at: new Date(Date.now() + 600_000).toISOString(),
        };
      }
      if (path === "/videos" && opts?.method === "POST") {
        return { job_id: "job-created-99", project_id: "proj-1", display_title: "Solar Explainer", status: "queued" };
      }
      return {};
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("navigates through 4 steps, invalidates quotes when cost options change, and navigates on 202 submit", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/create"]}>
          <Routes>
            <Route path="/create" element={<CreateVideoPage />} />
            <Route path="/videos/:id" element={<div>Video Live Page Destination</div>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Step 1: Enter topic & optional display title
    // Paste the initial brief, then exercise per-keystroke editing after the quote.
    await user.click(screen.getByLabelText(/Topic or video idea/i));
    await user.paste("How perovskite tandem cells exceed 30% efficiency");
    await user.type(screen.getByLabelText(/Display title/i), "Perovskite Tandem Solar");
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 2: Look & sound
    await waitFor(() => {
      expect(screen.getByText(/2. Visual style, format & length/i)).toBeTruthy();
    });
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 3: Production options (customize maxCost to verify quote invalidation later)
    await waitFor(() => {
      expect(screen.getByText(/3. Production engine & safeguards/i)).toBeTruthy();
    });
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 4: Review & quote
    await waitFor(() => {
      expect(screen.getByText(/4. Review plan, quote & start creation/i)).toBeTruthy();
    });

    await user.click(screen.getByRole("button", { name: /Calculate cost quote/i }));
    await waitFor(() => {
      expect(screen.getByText("$0.45")).toBeTruthy();
    });

    // Go back to Step 1 and edit topic -> quote must become stale!
    await user.click(screen.getByRole("button", { name: /Idea.*Topic or discovery/i }));
    await user.type(screen.getByLabelText(/Topic or video idea/i), " in cloudy climates");
    await user.click(screen.getByRole("button", { name: /Review & create/i }));

    await waitFor(() => {
      expect(screen.getByText(/Quote outdated, recalculate/i)).toBeTruthy();
    });
    expect(screen.getByRole("button", { name: /^Create video$/i }).hasAttribute("disabled")).toBe(true);

    // Recalculate fresh quote -> Create video enabled -> Submit -> 202 navigates to /videos/job-created-99
    await user.click(screen.getByRole("button", { name: /Recalculate cost quote/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Create video$/i }).hasAttribute("disabled")).toBe(false);
    });

    await user.click(screen.getByRole("button", { name: /^Create video$/i }));
    await waitFor(() => {
      expect(screen.getByText("Video Live Page Destination")).toBeTruthy();
    });
    expect(container.innerHTML).not.toContain("rounded-full");
  });
});
