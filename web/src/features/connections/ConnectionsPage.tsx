import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Search,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import {
  getWorkflowReadiness,
  request,
  type Account,
  type CodingEffort,
  type Connection,
  type ModelPreferences,
  type ResearchEffort,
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
import { Switch } from "../../design-system/components/Switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { DiagnosticsPanel } from "../../design-system/patterns/DiagnosticsPanel";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { ProviderSetupSheet } from "./ProviderSetupSheet";
import {
  extractCapabilityTags,
  getProviderCategory,
  getProviderMetaInfo,
  isProviderConnected,
  presentNormalizedProviderStatus,
  type EnrichedProvider,
  type ProviderTabCategory,
} from "./connections-types";

type ConnectionTab =
  | "all"
  | ProviderTabCategory
  | "ai_defaults";

const CATEGORY_TABS: Array<{ id: ConnectionTab; label: string }> = [
  { id: "all", label: "All AI models" },
  { id: "research", label: "Creative AI" },
  { id: "production", label: "Video creation engines" },
  { id: "speech", label: "Voice & audio" },
  { id: "video_generation", label: "Optional video gen" },
  { id: "ai_defaults", label: "AI model defaults" },
];

const RESEARCH_EFFORTS: Array<{ value: ResearchEffort; label: string }> = [
  { value: "minimal", label: "Minimal thinking (lowest cost)" },
  { value: "low", label: "Low thinking (fast)" },
  { value: "medium", label: "Medium thinking (balanced)" },
  { value: "high", label: "High thinking (deep verification)" },
];

const CODING_EFFORTS: Array<{ value: CodingEffort; label: string }> = [
  { value: "low", label: "Low thinking (fast drafts)" },
  { value: "medium", label: "Medium thinking (balanced default)" },
  { value: "high", label: "High thinking (complex scenes, higher cost)" },
];

export function ConnectionsPage() {
  const qc = useQueryClient();
  const { identity } = useSession();
  const [searchParams, setSearchParams] = useSearchParams();
  const isAdmin = hasCapability(identity, "admin");

  const activeTab = (searchParams.get("tab") as ConnectionTab) || "all";
  const [search, setSearch] = useState("");
  const [onlyConnected, setOnlyConnected] = useState(false);
  const [editingProviderId, setEditingProviderId] = useState<string | null>(null);

  // Surface OAuth callback banners safely from URL
  const oauthPlatform = searchParams.get("oauth_platform");
  const oauthError = searchParams.get("oauth_error");
  const oauthResult = searchParams.get("oauth_result");

  const readinessQuery = useQuery({
    queryKey: queryKeys.readiness(identity?.workspace_id),
    queryFn: getWorkflowReadiness,
  });

  const providersQuery = useQuery({
    queryKey: queryKeys.capabilities(),
    queryFn: () => request<EnrichedProvider[]>("/providers"),
  });

  const connectionsQuery = useQuery({
    queryKey: queryKeys.connections(),
    queryFn: () => request<Connection[]>("/connections"),
    enabled: isAdmin,
  });

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<Account[]>("/publish-accounts"),
  });

  const modelPrefsQuery = useQuery({
    queryKey: [...queryKeys.connectionsRoot(), "model-preferences"],
    queryFn: () => request<ModelPreferences>("/model-preferences"),
  });

  // Model defaults form state (separated clearly into Stage 1 Research vs Stage 2 Video coding)
  const [s1Provider, setS1Provider] = useState("auto");
  const [s1Model, setS1Model] = useState("");
  const [s1Effort, setS1Effort] = useState<ResearchEffort>("medium");
  const [s2Provider, setS2Provider] = useState("openai_agents");
  const [s2Model, setS2Model] = useState("");
  const [s2Effort, setS2Effort] = useState<CodingEffort>("medium");

  useEffect(() => {
    const prefs = modelPrefsQuery.data;
    if (!prefs) return;
    if (prefs.stage1) {
      setS1Provider(prefs.stage1.provider || "auto");
      setS1Model(prefs.stage1.model || "");
      if (prefs.stage1.reasoning_effort) setS1Effort(prefs.stage1.reasoning_effort);
    }
    if (prefs.stage2) {
      setS2Provider(prefs.stage2.provider || "openai_agents");
      setS2Model(prefs.stage2.model || "");
      if (prefs.stage2.reasoning_effort) setS2Effort(prefs.stage2.reasoning_effort);
    }
  }, [modelPrefsQuery.data]);

  const saveModelPrefsMutation = useMutation({
    mutationFn: () =>
      request<ModelPreferences>("/model-preferences", {
        method: "PUT",
        body: {
          stage1: {
            provider: s1Provider,
            model: s1Model.trim() || (s1Provider === "anthropic" ? "claude-sonnet-4-5" : "gpt-5.4-mini"),
            reasoning_effort: s1Effort,
          },
          stage2: {
            provider: s2Provider,
            model: s2Model.trim() || (s2Provider === "claude_managed" ? "claude-sonnet-4-5" : "gpt-6-astra"),
            reasoning_effort: s2Effort,
          },
        },
      }),
    onSuccess: () => {
      toast.success("Workspace AI model defaults updated.");
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.readiness(identity?.workspace_id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const quickTestMutation = useMutation({
    mutationFn: (connId: string) =>
      request(`/connections/${encodeURIComponent(connId)}/test`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Connection verified cleanly.");
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.readiness(identity?.workspace_id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const providers = providersQuery.data ?? [];
  const connections = connectionsQuery.data ?? [];
  const connectionByProvider = useMemo(() => {
    const map = new Map<string, Connection>();
    for (const c of connections) map.set(c.provider_id, c);
    return map;
  }, [connections]);

  const filteredProviders = useMemo(() => {
    const q = search.trim().toLowerCase();
    return providers.filter((p) => {
      const cat = getProviderCategory(p);
      if (cat === "publish") return false;
      if (activeTab !== "all" && activeTab !== "ai_defaults" && cat !== activeTab) return false;
      const connected = isProviderConnected(p, connectionByProvider.has(p.provider_id));
      if (onlyConnected && !connected) return false;
      if (!q) return true;
      const meta = getProviderMetaInfo(p);
      return `${p.label} ${p.provider_id} ${meta.role} ${p.reason ?? ""}`.toLowerCase().includes(q);
    });
  }, [providers, activeTab, onlyConnected, search, connectionByProvider]);

  const editingProvider = useMemo(
    () => providers.find((p) => p.provider_id === editingProviderId) ?? null,
    [providers, editingProviderId]
  );

  const stage1Providers = useMemo(
    () => providers.filter((p) => p.stage === "research"),
    [providers]
  );
  const stage2Providers = useMemo(
    () => providers.filter((p) => p.stage === "production" || p.provider_id.includes("agent") || p.provider_id.includes("managed")),
    [providers]
  );

  const readiness = readinessQuery.data;

  const setTab = (next: string) => {
    const copy = new URLSearchParams(searchParams);
    if (next === "all") copy.delete("tab");
    else copy.set("tab", next);
    setSearchParams(copy, { replace: true });
  };

  const rawTab = searchParams.get("tab");
  if (rawTab === "publish" || rawTab === "publishing" || oauthPlatform) {
    const forward = new URLSearchParams(searchParams);
    forward.delete("tab");
    const qs = forward.toString();
    return <Navigate to={qs ? `/connections/social?${qs}` : "/connections/social"} replace />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Models"
        subtitle="Verify OpenAI, Anthropic, Gemini, Voice/TTS, and coding engine readiness, manage API credentials securely, and set workspace AI defaults."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/connections/social">
              <Button variant="outline">Social Accounts</Button>
            </Link>
            <Link to="/create">
              <Button variant="primary">Create a video</Button>
            </Link>
          </div>
        }
      />

      {/* OAuth result notification banners */}
      {oauthPlatform && oauthError ? (
        <Surface role="alert" className="border-[var(--color-border-danger)] bg-[var(--color-danger-soft)]">
          <p className="text-[14px] font-semibold text-[var(--color-danger-ink)]">
            Could not connect {oauthPlatform === "youtube" ? "YouTube" : "Instagram"} ({oauthError})
          </p>
          <p className="mt-1 text-[13px] text-[var(--color-text)]">
            Restart the channel connection flow from the Publishing section below. Video creation remains available.
          </p>
        </Surface>
      ) : oauthPlatform && oauthResult === "authorized" ? (
        <Surface className="border-[var(--color-border-success)] bg-[var(--color-success-soft)]">
          <p className="text-[14px] font-semibold text-[var(--color-success-ink)]">
            {oauthPlatform === "youtube" ? "YouTube" : "Instagram"} channel connected cleanly.
          </p>
        </Surface>
      ) : null}

      {/* Top Workflow Readiness Summary — separates mandatory video pipeline from optional publishing */}
      {readiness ? (
        <Surface
          padded="md"
          className={
            readiness.can_create_videos
              ? "border-[var(--color-border-success)] bg-[var(--color-success-soft)]"
              : "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
          }
        >
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                {readiness.can_create_videos ? (
                  <CheckCircle2 className="h-5 w-5 text-[var(--color-success)]" aria-hidden="true" />
                ) : (
                  <AlertTriangle className="h-5 w-5 text-[var(--color-warning)]" aria-hidden="true" />
                )}
                <h2 className="text-[16px] font-semibold text-[var(--color-text)]">
                  {readiness.status_label}
                </h2>
              </div>
              <p className="text-[13px] text-[var(--color-text)]">{readiness.summary}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {readiness.checks.map((chk) => (
                <div
                  key={chk.key}
                  className="flex items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-white px-2.5 py-1.5 text-[12px]"
                >
                  <span
                    className={
                      chk.status === "ready"
                        ? "font-semibold text-[var(--color-success-ink)]"
                        : chk.status === "blocked"
                          ? "font-semibold text-[var(--color-danger-ink)]"
                          : "font-medium text-[var(--color-text-muted)]"
                    }
                  >
                    {chk.label}:
                  </span>
                  <span className="text-[var(--color-text)]">{chk.provider_label}</span>
                  {!chk.required && chk.status === "optional_missing" ? (
                    <span className="text-[var(--color-text-muted)]">(Optional)</span>
                  ) : null}
                </div>
              ))}
            </div>
          </div>
        </Surface>
      ) : null}

      {/* Category Tabs */}
      <Tabs value={activeTab} onValueChange={setTab}>
        <TabsList aria-label="Service categories">
          {CATEGORY_TABS.map((t) => (
            <TabsTrigger key={t.id} value={t.id}>
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="ai_defaults" className="space-y-6">
          <Surface padded="lg">
            <div className="mb-5 flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)] pb-4">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                  Workspace default AI engines & models
                </h2>
                <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
                  Separate research & script models from video coding agents so you never unknowingly spend premium compute on routine steps.
                </p>
              </div>
              <Badge intent="neutral">Applies cleanly to new videos unless overridden</Badge>
            </div>

            {modelPrefsQuery.isLoading ? (
              <LoadingState variant="rows" count={3} label="Loading AI model defaults" />
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  saveModelPrefsMutation.mutate();
                }}
                className="space-y-6"
              >
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                  {/* Stage 1 */}
                  <Surface muted padded="md" className="space-y-4">
                    <div className="flex items-center gap-2">
                      <SlidersHorizontal className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                        Research & script AI (Stage 1)
                      </h3>
                    </div>
                    <FormField label="Research provider">
                      {({ id }) => (
                        <SelectNative
                          id={id}
                          disabled={!isAdmin}
                          value={s1Provider}
                          onChange={(e) => setS1Provider(e.target.value)}
                        >
                          <option value="auto">Automatic workspace choice</option>
                          {stage1Providers.map((p) => (
                            <option key={p.provider_id} value={p.provider_id}>
                              {p.label}
                            </option>
                          ))}
                        </SelectNative>
                      )}
                    </FormField>
                    <FormField
                      label="Research model ID"
                      helper="Leave default unless you want an explicit model tier."
                    >
                      {({ id }) => (
                        <Input
                          id={id}
                          disabled={!isAdmin}
                          value={s1Model}
                          onChange={(e) => setS1Model(e.target.value)}
                          placeholder="gpt-5.4-mini"
                        />
                      )}
                    </FormField>
                    <FormField label="AI thinking level">
                      {({ id }) => (
                        <SelectNative
                          id={id}
                          disabled={!isAdmin}
                          value={s1Effort}
                          onChange={(e) => setS1Effort(e.target.value as ResearchEffort)}
                        >
                          {RESEARCH_EFFORTS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </SelectNative>
                      )}
                    </FormField>
                  </Surface>

                  {/* Stage 2 */}
                  <Surface muted padded="md" className="space-y-4">
                    <div className="flex items-center gap-2">
                      <Settings2 className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                        Video creation coding engine (Stage 2)
                      </h3>
                    </div>
                    <FormField label="Video coding engine">
                      {({ id }) => (
                        <SelectNative
                          id={id}
                          disabled={!isAdmin}
                          value={s2Provider}
                          onChange={(e) => setS2Provider(e.target.value)}
                        >
                          {stage2Providers.length === 0 ? (
                            <>
                              <option value="openai_agents">OpenAI Managed Agents</option>
                              <option value="claude_managed">Claude Managed Agents</option>
                            </>
                          ) : (
                            stage2Providers.map((p) => (
                              <option key={p.provider_id} value={p.provider_id}>
                                {p.label}
                              </option>
                            ))
                          )}
                        </SelectNative>
                      )}
                    </FormField>
                    <FormField label="Coding agent model ID">
                      {({ id }) => (
                        <Input
                          id={id}
                          disabled={!isAdmin}
                          value={s2Model}
                          onChange={(e) => setS2Model(e.target.value)}
                          placeholder="gpt-6-astra"
                        />
                      )}
                    </FormField>
                    <FormField
                      label="Coding thinking level"
                      helper={
                        s2Effort === "high"
                          ? "High thinking uses more tokens and increases per-video spend ceilings."
                          : undefined
                      }
                    >
                      {({ id }) => (
                        <SelectNative
                          id={id}
                          disabled={!isAdmin}
                          value={s2Effort}
                          onChange={(e) => setS2Effort(e.target.value as CodingEffort)}
                        >
                          {CODING_EFFORTS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </SelectNative>
                      )}
                    </FormField>
                  </Surface>
                </div>

                {saveModelPrefsMutation.error ? (
                  <ErrorState error={saveModelPrefsMutation.error} />
                ) : null}

                {isAdmin ? (
                  <div className="flex justify-end">
                    <Button
                      type="submit"
                      variant="primary"
                      pending={saveModelPrefsMutation.isPending}
                      pendingText="Saving defaults..."
                    >
                      Save AI defaults
                    </Button>
                  </div>
                ) : (
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Only workspace administrators can update workspace-wide default models.
                  </p>
                )}
              </form>
            )}
          </Surface>
        </TabsContent>

        {activeTab !== "ai_defaults" ? (
          <TabsContent value={activeTab} className="space-y-4">
            {/* Filter controls */}
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="relative w-full sm:max-w-sm">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
                  aria-hidden="true"
                />
                <Input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search providers (e.g. OpenAI, YouTube, ElevenLabs)..."
                  aria-label="Search providers"
                  className="pl-9"
                />
              </div>

              <label className="inline-flex cursor-pointer items-center gap-2.5 text-[14px] font-medium text-[var(--color-text)]">
                <Switch checked={onlyConnected} onCheckedChange={setOnlyConnected} />
                <span>Show only connected services</span>
              </label>
            </div>

            {providersQuery.isLoading ? (
              <LoadingState variant="cards" count={6} label="Loading studio providers" />
            ) : providersQuery.error ? (
              <ErrorState error={providersQuery.error} onRetry={() => void providersQuery.refetch()} />
            ) : filteredProviders.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
                title="No matching services"
                description="Try clearing your search or disabling the Connected only filter."
                action={
                  <Button
                    variant="outline"
                    onClick={() => {
                      setSearch("");
                      setOnlyConnected(false);
                      setTab("all");
                    }}
                  >
                    Reset filters
                  </Button>
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                {filteredProviders.map((provider) => {
                  const meta = getProviderMetaInfo(provider);
                  const statusInfo = presentNormalizedProviderStatus(provider.status);
                  const conn = connectionByProvider.get(provider.provider_id);
                  const connected = isProviderConnected(provider, Boolean(conn));
                  const tags = extractCapabilityTags(provider).slice(0, 3);

                  return (
                    <Surface key={provider.provider_id} className="flex flex-col justify-between gap-4">
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
                            {provider.label}
                          </h3>
                          <StatusBadge
                            status={provider.status}
                            labelOverride={statusInfo.label}
                            intentOverride={statusInfo.intent}
                          />
                        </div>

                        <p className="text-[13px] leading-relaxed text-[var(--color-text-muted)]">
                          {meta.role}
                        </p>

                        {provider.reason ? (
                          <p className="text-[12px] text-[var(--color-text)]">{provider.reason}</p>
                        ) : null}

                        {tags.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5">
                            {tags.map((t) => (
                              <Badge key={t} intent="neutral">
                                {t}
                              </Badge>
                            ))}
                          </div>
                        ) : null}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
                        <span className="text-[11px] text-[var(--color-text-muted)]">
                          {typeof provider.verification?.checked_at === "string"
                            ? `Checked ${formatDateTime(provider.verification.checked_at)}`
                            : provider.verification?.checked_at
                              ? "Verified"
                              : provider.credential_source === "environment"
                                ? "Host environment"
                                : connected
                                  ? "Credentials saved"
                                  : "Not connected"}
                        </span>

                        <div className="flex items-center gap-2">
                          {conn && isAdmin ? (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => quickTestMutation.mutate(conn.id)}
                              disabled={quickTestMutation.isPending}
                            >
                              <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Test</span>
                            </Button>
                          ) : null}
                          <Button
                            variant={connected ? "outline" : "primary"}
                            size="sm"
                            onClick={() => setEditingProviderId(provider.provider_id)}
                          >
                            {meta.oauthPlatform
                              ? "Manage channel"
                              : connected
                                ? "Configure"
                                : meta.noCredentialsNeeded
                                  ? "Inspect"
                                  : "Connect"}
                          </Button>
                        </div>
                      </div>
                    </Surface>
                  );
                })}
              </div>
            )}

            {isAdmin && providers.length > 0 ? (
              <DiagnosticsPanel
                title="Raw provider verification inventory"
                description="Full capability matrix and live probe diagnostics for administrators."
                data={{ providers, connections_count: connections.length }}
              />
            ) : null}
          </TabsContent>
        ) : null}
      </Tabs>

      <ProviderSetupSheet
        provider={editingProvider}
        connection={editingProvider ? connectionByProvider.get(editingProvider.provider_id) : undefined}
        oauthAccounts={accountsQuery.data ?? []}
        canManage={isAdmin}
        onOpenChange={(open) => {
          if (!open) setEditingProviderId(null);
        }}
      />
    </div>
  );
}
