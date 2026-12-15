import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Identity } from "../../lib/api-client";
import { UsagePage } from "./UsagePage";

const mockRequest = vi.fn();
const mockUseSession = vi.fn();

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    request: (...args: unknown[]) => mockRequest(...args),
  };
});

vi.mock("../../app/providers", () => ({
  useSession: () => mockUseSession(),
}));

// ResponsiveContainer relies on ResizeObserver / element dimensions in jsdom
vi.mock("recharts", async (importOriginal) => {
  const actual = await importOriginal<typeof import("recharts")>();
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 640, height: 280 }}>{children}</div>
    ),
  };
});

function renderUsage() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/usage"]}>
        <UsagePage />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("UsagePage spending transparency and permissions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("blocks non-admin members cleanly with a helpful permission notice", async () => {
    const viewerIdentity: Identity = {
      id: "u1",
      email: "viewer@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["viewer"],
    };
    mockUseSession.mockReturnValue({ identity: viewerIdentity, isLoading: false });

    renderUsage();

    await waitFor(() => {
      expect(screen.getByText(/Administrator permission required \(403\)/i)).toBeTruthy();
    });
    expect(mockRequest).not.toHaveBeenCalled();
  });

  it("distinguishes actual spend, reserved budget, unpriced records, and provides accessible table fallback", async () => {
    const adminIdentity: Identity = {
      id: "u-admin",
      email: "admin@studio.test",
      workspace_id: "ws-1",
      workspace_name: "Test Studio",
      roles: ["admin"],
    };
    mockUseSession.mockReturnValue({ identity: adminIdentity, isLoading: false });

    mockRequest.mockImplementation(async (path: string) => {
      if (path.startsWith("/usage/forecast")) {
        return {
          kpis: {
            actual_recorded_usd: 14.2,
            committed_active_reservations_usd: 5.0,
            reserved_usd: 5.0,
            estimated_unbilled_usd: 1.8,
            unpriced_records_count: 2,
          },
          by_provider: [
            { provider: "openai", amount_usd: 10.2, records: 3 },
            { provider: "elevenlabs", amount_usd: null, records: 2 },
          ],
          by_stage: [{ stage: "stage1", amount_usd: 10.2, records: 3 }],
          recommendations: [],
        };
      }
      if (path.startsWith("/usage")) {
        return {
          total_amount: 14.2,
          currency: "USD",
          summary: {
            group_by: "provider",
            by_basis: {
              provider_reported: { amount: 10.2, records: 3 },
              observed: { amount: 4.0, records: 1 },
              estimated: { amount: 1.8, records: 1 },
              unavailable: { amount: null, records: 2 },
            },
            groups: [],
          },
          settlement: {
            settlement_state: "settled",
            pending_operations_count: 0,
            pending_estimated_usd: 0,
            failed_records_count: 0,
            failed_chargeable_usd: 0,
            provider_reported_usd: 10.2,
            observed_usd: 4.0,
            reserved_usd: 5.0,
            estimated_usd: 1.8,
            unpriced_records: 2,
          },
          records: [
            {
              id: 1,
              job_id: "job-1",
              provider: "openai",
              stage: "stage1",
              amount: 10.2,
              basis: "provider_reported",
              created_at: "2026-12-14T10:00:00Z",
            },
            {
              id: 2,
              job_id: "job-1",
              provider: "elevenlabs",
              stage: "narration",
              amount: null,
              basis: "unavailable",
              created_at: "2026-12-14T10:05:00Z",
            },
          ],
        };
      }
      if (path === "/settings") {
        return { max_daily_spend: 50, session_budget_warning_percent: 80 };
      }
      return {};
    });

    const user = userEvent.setup();
    const { container } = renderUsage();

    await waitFor(() => {
      expect(screen.getByText("$14.20")).toBeTruthy();
    });
    expect(screen.getByText("$5.00")).toBeTruthy();

    // Switch to accessible table equivalent of the chart
    const tableToggle = screen.getByRole("button", { name: /Show chart data as table/i });
    await user.click(tableToggle);

    // Also switch to Records tab to verify Unpriced row rendering in ledger table
    await user.click(screen.getByRole("tab", { name: /Records/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Unpriced/i).length).toBeGreaterThan(0);
    });
    expect(container.innerHTML).not.toContain("rounded-full");
  });
});
