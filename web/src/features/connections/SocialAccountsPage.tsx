import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  CheckSquare,
  ExternalLink,
  Instagram,
  Plus,
  Square,
  Trash2,
  Youtube,
} from "lucide-react";
import {
  getPendingYouTubeChannels,
  request,
  selectYouTubeChannels,
  updatePublishAccount,
  type EnrichedPublishAccount,
} from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { presentError } from "../../lib/error-messages";
import { hasCapability } from "../../lib/permissions";
import { formatDateTime } from "../../lib/time";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { GlobalSchedulesPanel } from "./GlobalSchedulesPanel";

function AccountCard({
  account,
  canManage,
}: {
  account: EnrichedPublishAccount;
  canManage: boolean;
}) {
  const qc = useQueryClient();
  const [dailyCap, setDailyCap] = useState(
    account.daily_publish_cap != null ? String(account.daily_publish_cap) : ""
  );
  const [defaultFormat, setDefaultFormat] = useState<"auto" | "shorts" | "long_form">(
    account.default_format ?? "auto"
  );

  useEffect(() => {
    setDailyCap(account.daily_publish_cap != null ? String(account.daily_publish_cap) : "");
    setDefaultFormat(account.default_format ?? "auto");
  }, [account.daily_publish_cap, account.default_format]);

  const updateMutation = useMutation({
    mutationFn: () =>
      updatePublishAccount(account.id, {
        daily_publish_cap: dailyCap.trim() ? Math.max(1, Math.min(50, Number(dailyCap))) : null,
        default_format: defaultFormat,
      }),
    onSuccess: () => {
      toast.success(`Updated publishing settings for ${account.name}.`);
      void qc.invalidateQueries({ queryKey: queryKeys.accounts() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const disconnectMutation = useMutation({
    mutationFn: () =>
      request(`/publish-accounts/${encodeURIComponent(account.id)}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success(`Disconnected ${account.name}.`);
      void qc.invalidateQueries({ queryKey: queryKeys.accounts() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const isYouTube = account.platform === "youtube";
  const shortsSched = account.assigned_schedules?.shorts;
  const longSched = account.assigned_schedules?.long_form;

  return (
    <Surface padded="md" className="flex flex-col justify-between gap-4">
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            {isYouTube ? (
              <Youtube className="h-5 w-5 shrink-0 text-[var(--color-youtube)]" aria-hidden="true" />
            ) : (
              <Instagram className="h-5 w-5 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
            )}
            <div className="min-w-0">
              <h3 className="truncate text-[16px] font-semibold text-[var(--color-text)]">
                {account.name}
              </h3>
              <p className="truncate text-[12px] text-[var(--color-text-muted)]">
                {isYouTube ? "YouTube" : "Instagram"} · {account.remote_account_id}
              </p>
            </div>
          </div>
          <StatusBadge status={account.status} />
        </div>

        <div className="flex flex-wrap gap-1.5">
          {account.oauth_grant_id ? (
            <Badge intent="neutral">Grant {account.oauth_grant_id.slice(0, 8)}</Badge>
          ) : null}
          {shortsSched ? (
            <Badge intent="info">
              Shorts: {shortsSched.release_windows.join(", ")} ({shortsSched.timezone})
            </Badge>
          ) : null}
          {longSched && isYouTube ? (
            <Badge intent="neutral">
              Long-Form: {longSched.release_windows.join(", ")} ({longSched.timezone})
            </Badge>
          ) : null}
        </div>

        {canManage ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 border-t border-[var(--color-border)] pt-3">
            <FormField label="Per-account daily cap" helper="Blank uses global cap.">
              {({ id }) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  max={50}
                  value={dailyCap}
                  onChange={(e) => setDailyCap(e.target.value)}
                  placeholder="Global default"
                />
              )}
            </FormField>
            <FormField label="Default format">
              {({ id }) => (
                <SelectNative
                  id={id}
                  value={defaultFormat}
                  onChange={(e) => setDefaultFormat(e.target.value as "auto" | "shorts" | "long_form")}
                >
                  <option value="auto">Auto by aspect ratio</option>
                  <option value="shorts">Shorts (9:16)</option>
                  <option value="long_form">Long-Form (16:9)</option>
                </SelectNative>
              )}
            </FormField>
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
        <span className="text-[11px] text-[var(--color-text-muted)]">
          {account.last_verified_at
            ? `Verified ${formatDateTime(account.last_verified_at)}`
            : "Pending verification"}
        </span>
        {canManage ? (
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              pending={updateMutation.isPending}
              onClick={() => updateMutation.mutate()}
            >
              Save limits
            </Button>
            <Button
              variant="ghost"
              size="sm"
              pending={disconnectMutation.isPending}
              onClick={() => disconnectMutation.mutate()}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Disconnect</span>
            </Button>
          </div>
        ) : null}
      </div>
    </Surface>
  );
}

export function SocialAccountsPage() {
  const qc = useQueryClient();
  const { identity } = useSession();
  const [searchParams, setSearchParams] = useSearchParams();
  const isAdmin = hasCapability(identity, "admin");

  const oauthPlatform = searchParams.get("oauth_platform");
  const oauthError = searchParams.get("oauth_error");
  const oauthResult = searchParams.get("oauth_result");
  const selectionId = searchParams.get("selection_id") || "";

  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<EnrichedPublishAccount[]>("/publish-accounts"),
  });

  const pendingQuery = useQuery({
    queryKey: ["youtube-pending-channels", selectionId],
    queryFn: () => getPendingYouTubeChannels(selectionId),
    enabled: Boolean(isAdmin && oauthResult === "select_channels" && selectionId),
  });

  useEffect(() => {
    if (pendingQuery.data?.channels) {
      setSelectedIds(pendingQuery.data.channels.map((ch) => ch.remote_account_id));
    }
  }, [pendingQuery.data]);

  const connectPlatformMutation = useMutation({
    mutationFn: (platform: "youtube" | "instagram") =>
      request<{ authorization_url: string }>(`/publish-accounts/${platform}/connect`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      if (res.authorization_url) {
        window.location.assign(res.authorization_url);
      }
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const selectChannelsMutation = useMutation({
    mutationFn: () => selectYouTubeChannels(selectionId, selectedIds),
    onSuccess: (connected) => {
      toast.success(`Connected ${connected.length} YouTube channel(s).`);
      const next = new URLSearchParams(searchParams);
      next.delete("selection_id");
      next.set("oauth_result", "authorized");
      setSearchParams(next, { replace: true });
      void qc.invalidateQueries({ queryKey: queryKeys.accounts() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const toggleChannel = (channelId: string) => {
    setSelectedIds((prev) =>
      prev.includes(channelId) ? prev.filter((id) => id !== channelId) : [...prev, channelId]
    );
  };

  const accounts = accountsQuery.data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Social Accounts"
        subtitle="Connect multiple YouTube channels and Instagram accounts, set per-account daily limits, and manage split Shorts vs Long-Form release schedules."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/connections/ai">
              <Button variant="outline">AI Models</Button>
            </Link>
            {isAdmin ? (
              <>
                <Button
                  variant="primary"
                  pending={connectPlatformMutation.isPending}
                  onClick={() => connectPlatformMutation.mutate("youtube")}
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Connect YouTube</span>
                </Button>
                <Button
                  variant="outline"
                  pending={connectPlatformMutation.isPending}
                  onClick={() => connectPlatformMutation.mutate("instagram")}
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Connect Instagram</span>
                </Button>
              </>
            ) : null}
          </div>
        }
      />

      {oauthPlatform && oauthError ? (
        <Surface role="alert" className="border-[var(--color-border-danger)] bg-[var(--color-danger-soft)]">
          <p className="text-[14px] font-semibold text-[var(--color-danger-ink)]">
            Could not connect {oauthPlatform === "youtube" ? "YouTube" : "Instagram"} ({oauthError})
          </p>
          <p className="mt-1 text-[13px] text-[var(--color-text)]">
            Start the OAuth connection again from the buttons above. Existing connected channels remain active.
          </p>
        </Surface>
      ) : oauthPlatform && oauthResult === "authorized" ? (
        <Surface className="border-[var(--color-border-success)] bg-[var(--color-success-soft)]">
          <p className="text-[14px] font-semibold text-[var(--color-success-ink)]">
            {oauthPlatform === "youtube" ? "YouTube" : "Instagram"} account(s) connected cleanly.
          </p>
        </Surface>
      ) : null}

      {oauthResult === "select_channels" && selectionId && isAdmin ? (
        <Surface padded="lg" className="space-y-4 border-[var(--color-primary)] bg-[var(--color-primary-soft)]">
          <div>
            <h2 className="text-[16px] font-semibold text-[var(--color-text)]">
              Select YouTube channels to connect
            </h2>
            <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
              Your Google authorization exposed multiple YouTube channels. Choose which channels to connect to this workspace.
            </p>
          </div>
          {pendingQuery.isLoading ? (
            <LoadingState variant="rows" count={3} label="Loading discovered YouTube channels" />
          ) : pendingQuery.error ? (
            <ErrorState error={pendingQuery.error} />
          ) : (
            <div className="space-y-2">
              {(pendingQuery.data?.channels ?? []).map((ch) => {
                const checked = selectedIds.includes(ch.remote_account_id);
                return (
                  <button
                    key={ch.remote_account_id}
                    type="button"
                    onClick={() => toggleChannel(ch.remote_account_id)}
                    className="flex w-full items-center justify-between gap-3 rounded-[8px] border border-[var(--color-border)] bg-white p-3 text-left"
                  >
                    <span className="flex items-center gap-3 min-w-0">
                      {checked ? (
                        <CheckSquare className="h-4 w-4 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                      ) : (
                        <Square className="h-4 w-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
                      )}
                      <span className="min-w-0">
                        <span className="block truncate text-[14px] font-semibold text-[var(--color-text)]">
                          {ch.name}
                        </span>
                        <span className="block truncate text-[12px] text-[var(--color-text-muted)]">
                          {ch.handle ? `${ch.handle} · ` : ""}
                          {ch.remote_account_id}
                        </span>
                      </span>
                    </span>
                    {ch.already_connected ? <Badge intent="success">Already connected</Badge> : null}
                  </button>
                );
              })}
              <div className="flex justify-end gap-2 pt-2">
                <Button
                  variant="primary"
                  disabled={selectedIds.length === 0}
                  pending={selectChannelsMutation.isPending}
                  onClick={() => selectChannelsMutation.mutate()}
                >
                  Connect {selectedIds.length} selected channel(s)
                </Button>
              </div>
            </div>
          )}
        </Surface>
      ) : null}

      {accountsQuery.isLoading ? (
        <LoadingState variant="cards" count={3} label="Loading connected social accounts" />
      ) : accountsQuery.error ? (
        <ErrorState error={accountsQuery.error} onRetry={() => void accountsQuery.refetch()} />
      ) : accounts.length === 0 ? (
        <EmptyState
          icon={<ExternalLink className="h-5 w-5" aria-hidden="true" />}
          title="No social accounts connected yet"
          description="Connect one or more YouTube channels or Instagram professional accounts to schedule approved releases."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {accounts.map((acc) => (
            <AccountCard key={acc.id} account={acc} canManage={isAdmin} />
          ))}
        </div>
      )}

      <GlobalSchedulesPanel canManage={isAdmin} />
    </div>
  );
}
