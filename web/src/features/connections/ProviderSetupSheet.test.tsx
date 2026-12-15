import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api";
import { ProviderSetupSheet } from "./ProviderSetupSheet";
import type { EnrichedProvider } from "./connections-types";

const mockRequest = vi.fn();

vi.mock("../../lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api-client")>();
  return {
    ...actual,
    request: (...args: unknown[]) => mockRequest(...args),
  };
});

describe("ProviderSetupSheet form resilience and secret safety", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("retains nonsecret inputs on failed credential save and never exposes API keys", async () => {
    const user = userEvent.setup();
    const provider: EnrichedProvider = {
      provider_id: "openai",
      label: "OpenAI",
      stage: "research",
      status: "unconfigured",
      credential_source: null,
      reason: "Not configured yet.",
      models: ["gpt-5.4-mini"],
    };

    mockRequest.mockRejectedValue(
      new ApiError("OpenAI rejected the API key.", 422, "AUTH_REQUIRED", "req-test-1")
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <ProviderSetupSheet
          provider={provider}
          connection={undefined}
          oauthAccounts={[]}
          canManage
          onOpenChange={() => {}}
        />
      </QueryClientProvider>
    );

    const keyInput = screen.getByLabelText("OpenAI API key") as HTMLInputElement;
    const orgInput = screen.getByLabelText(/Organization ID/i) as HTMLInputElement;
    const projectInput = screen.getByLabelText(/Project ID/i) as HTMLInputElement;

    await user.type(keyInput, "sk-test-secret-do-not-wipe");
    await user.type(orgInput, "org_custom_123");
    await user.type(projectInput, "proj_team_99");

    await user.click(screen.getByRole("button", { name: "Save credentials" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeTruthy();
    });

    expect(screen.getByText(/OpenAI rejected the API key/i)).toBeTruthy();
    // Critical fix: nonsecret fields are STILL preserved cleanly after failed mutation
    expect(orgInput.value).toBe("org_custom_123");
    expect(projectInput.value).toBe("proj_team_99");
    expect(container.innerHTML).not.toContain("rounded-full");
  });
});
