import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Bell,
  Building2,
  Coins,
  Cpu,
  HardDrive,
  RotateCcw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { Switch } from "../../design-system/components/Switch";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { DiagnosticsPanel } from "../../design-system/patterns/DiagnosticsPanel";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import { StatCard } from "../../design-system/patterns/StatCard";
import {
  addMember,
  listMembers,
  request,
  type AgentModelPolicy,
  type Identity,
  type NotificationPreferences,
  type OperationsCapacitySnapshot,
  type ProductionPreset,
} from "../../lib/api-client";
import { hasCapability, roleSummaryLabel } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { formatDateTime, formatUsd } from "../../lib/time";
import { inviteMemberSchema } from "../../lib/validation";

type SettingsCategory =
  | "workspace"
  | "team"
  | "spending"
  | "production"
  | "notifications"
  | "diagnostics";

interface WorkspaceSettings {
  paused: boolean;
  max_concurrent_jobs: number;
  max_daily_spend: number;
  session_budget_warning_percent: number;
  dual_approval: boolean;
  default_workflow_engine: "legacy" | "langgraph_v1";
  allow_voice_cloning: boolean;
  agent_model_policy?: AgentModelPolicy | null;
  production_presets?: Record<string, unknown>;
  rollout_controls?: {
    workflow_canary_percent: number;
    default_storyboard_wire_version: "1.0" | "2.0";
    enable_creative_critic_rollout: boolean;
    enable_scene_parallel_rollout: boolean;
    enable_agent_editor_rollout: boolean;
    max_repair_cycles_cap: number;
    blocked_feature_flags: string[];
  };
}

const defaultRollout: NonNullable<WorkspaceSettings["rollout_controls"]> = {
  workflow_canary_percent: 100, default_storyboard_wire_version: "2.0",
  enable_creative_critic_rollout: false, enable_scene_parallel_rollout: false,
  enable_agent_editor_rollout: false, max_repair_cycles_cap: 3, blocked_feature_flags: [],
};

interface AuditEntry {
  id: string;
  created_at?: string;
  action?: string;
  actor_id?: string;
  subject?: string;
  details?: unknown;
}

interface ArtifactGcReport {
  schema_version?: string;
  dry_run: boolean;
  grace_seconds: number;
  quarantine_seconds: number;
  scanned_objects: number;
  referenced_count: number;
  protected_recent_count: number;
  protected_active_count: number;
  orphan_candidates: Array<{ storage_key: string; bytes: number; age_seconds: number }>;
  quarantined: Array<{ storage_key: string; bytes: number }>;
  deleted: Array<{ storage_key: string; bytes: number; would_delete?: boolean }>;
  restored: Array<{ storage_key: string; reason: string }>;
  work_dirs_candidates: Array<{ job_id: string; status: string; bytes: number }>;
  work_dirs_cleaned: Array<{ job_id: string; status: string; bytes: number }>;
  expired_drafts_cleaned: number;
  reclaimed_bytes: number;
  errors: string[];
  checked_at: string;
}

interface InviteFormValues {
  email: string;
  password: string;
  roles: Array<"admin" | "producer" | "reviewer" | "publisher" | "viewer">;
}

const DEFAULT_SETTINGS: WorkspaceSettings = {
  paused: false,
  max_concurrent_jobs: 2,
  max_daily_spend: 10,
  session_budget_warning_percent: 80,
  dual_approval: false,
  default_workflow_engine: "langgraph_v1",
  allow_voice_cloning: false,
  agent_model_policy: null,
};

const DEFAULT_NOTIFICATIONS: NotificationPreferences = {
  failures: true,
  approvals: true,
  deliverables: true,
  publishing: true,
  budgeting: true,
  toasts: true,
  sound_alerts: false,
  quiet_mode: false,
};

const NOTIFICATION_ITEMS: Array<{
  key: keyof NotificationPreferences;
  label: string;
  description: string;
}> = [
  {
    key: "failures",
    label: "Production failures and interruptions",
    description: "Alert immediately when a video fails, hits a block, or is canceled.",
  },
  {
    key: "approvals",
    label: "Videos awaiting review",
    description: "Notify when a creative plan or rendered video reaches human review.",
  },
  {
    key: "deliverables",
    label: "Saved production outputs",
    description: "Notify when scripts, narration stems, or multi-platform deliverables finish.",
  },
  {
    key: "publishing",
    label: "Publishing results",
    description: "Report confirmed live posts and publishing retry alerts.",
  },
  {
    key: "budgeting",
    label: "Budget warnings",
    description: "Notify when a coding session approaches its warning threshold or hits a cap.",
  },
  {
    key: "toasts",
    label: "Show new updates while I work",
    description: "Display non-blocking in-app toast banners for incoming alerts.",
  },
  {
    key: "sound_alerts",
    label: "Play gentle sound alert for new updates",
    description: "Uses Web Audio chime when no video or audio element is currently playing.",
  },
  {
    key: "quiet_mode",
    label: "Quiet mode (mute sounds while keeping notifications)",
    description: "Overrides sound alerts locally while preserving inbox and toast notifications.",
  },
];

const WORKSPACE_ROLES: Array<{
  id: "viewer" | "producer" | "reviewer" | "publisher" | "admin";
  label: string;
  summary: string;
}> = [
  { id: "viewer", label: "Viewer", summary: "Read-only access to projects and videos." },
  { id: "producer", label: "Creator (Producer)", summary: "Create videos, manage Autopilot, and use skills." },
  { id: "reviewer", label: "Reviewer", summary: "Inspect renders and approve or request revisions." },
  { id: "publisher", label: "Publisher", summary: "Schedule and publish approved videos." },
  { id: "admin", label: "Workspace Admin", summary: "Full billing, team, connection, and diagnostics control." },
];

function words(value: string): string {
  return value.replace(/[._]/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / Math.pow(1024, idx)).toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

async function fetchNotificationSettings(): Promise<NotificationPreferences> {
  return request<NotificationPreferences>("/notification-preferences");
}

async function updateNotificationSettings(body: NotificationPreferences): Promise<NotificationPreferences> {
  return request<NotificationPreferences>("/notification-preferences", { method: "PUT", body });
}

async function fetchHealthReport(): Promise<Record<string, unknown>> {
  return request<Record<string, unknown>>("/health/ready");
}

function ScopeHeader({
  title,
  description,
  scopeLabel,
  scopeIntent = "info",
}: {
  title: string;
  description: string;
  scopeLabel: string;
  scopeIntent?: "info" | "brand" | "attention";
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)] pb-4">
      <div className="min-w-0">
        <h2 className="text-[18px] font-semibold text-[var(--color-text)]">{title}</h2>
        <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">{description}</p>
      </div>
      <Badge intent={scopeIntent}>{scopeLabel}</Badge>
    </div>
  );
}

function AdminGateNotice({ sectionTitle }: { sectionTitle: string }) {
  return (
    <EmptyState
      icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
      title={`${sectionTitle} requires workspace admin access`}
      description="Workspace-wide policy, team membership, spending caps, and system diagnostics can only be viewed and modified by workspace administrators. You can still configure your personal notification preferences."
    />
  );
}

export function SettingsPage() {
  const { identity, isLoading: sessionLoading } = useSession();
  const isAdmin = hasCapability(identity, "admin");
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const categories = useMemo(() => {
    const base: Array<{
      id: SettingsCategory;
      label: string;
      icon: typeof Building2;
      adminOnly?: boolean;
    }> = [
      { id: "workspace", label: "Workspace", icon: Building2 },
      { id: "team", label: "Team & access", icon: Users },
      { id: "spending", label: "Spending limits", icon: Coins },
      { id: "production", label: "Production defaults", icon: Sliders },
      { id: "notifications", label: "Notifications", icon: Bell },
    ];
    if (isAdmin) {
      base.push({ id: "diagnostics", label: "Advanced diagnostics", icon: Cpu, adminOnly: true });
    }
    return base;
  }, [isAdmin]);

  const rawSection = searchParams.get("section") as SettingsCategory | null;
  const activeCategory: SettingsCategory = useMemo(() => {
    if (rawSection && categories.some((c) => c.id === rawSection)) {
      return rawSection;
    }
    return isAdmin ? "workspace" : "notifications";
  }, [rawSection, categories, isAdmin]);

  const setCategory = (next: SettingsCategory) => {
    const params = new URLSearchParams(searchParams);
    params.set("section", next);
    setSearchParams(params, { replace: true });
  };

  // Queries
  const settingsQuery = useQuery({
    queryKey: queryKeys.settings(),
    queryFn: ({ signal }) => request<WorkspaceSettings>("/settings", { signal }),
    enabled: isAdmin,
  });

  const membersQuery = useQuery({
    queryKey: queryKeys.members(),
    queryFn: () => listMembers(),
    enabled: isAdmin && activeCategory === "team",
  });

  const presetsQuery = useQuery({
    queryKey: ["avs", "production-presets"],
    queryFn: ({ signal }) => request<ProductionPreset[]>("/production-presets", { signal }),
    enabled: isAdmin && activeCategory === "production",
  });

  const notificationsQuery = useQuery({
    queryKey: [...queryKeys.notificationsRoot(), "settings"],
    queryFn: fetchNotificationSettings,
    enabled: Boolean(identity),
  });

  const capacityQuery = useQuery({
    queryKey: queryKeys.capacity(),
    queryFn: ({ signal }) => request<OperationsCapacitySnapshot>("/operations/capacity", { signal }),
    enabled: isAdmin && activeCategory === "diagnostics",
    refetchInterval: isAdmin && activeCategory === "diagnostics" ? 5_000 : false,
  });

  const healthQuery = useQuery({
    queryKey: queryKeys.health(),
    queryFn: fetchHealthReport,
    enabled: isAdmin && activeCategory === "diagnostics",
    refetchInterval: isAdmin && activeCategory === "diagnostics" ? 15_000 : false,
  });

  const renderHealthQuery = useQuery({
    queryKey: [...queryKeys.health(), "render"],
    queryFn: ({ signal }) => request<Record<string, unknown>>("/health/render", { signal }),
    enabled: isAdmin && activeCategory === "diagnostics",
    retry: false,
  });

  const auditQuery = useQuery({
    queryKey: [...queryKeys.settingsRoot(), "audit"],
    queryFn: ({ signal }) => request<AuditEntry[]>("/audit", { signal }),
    enabled: isAdmin && activeCategory === "diagnostics",
  });

  // Form states initialized from server, preserved intact on failed save
  const serverSettings = useMemo<WorkspaceSettings>(
    () => ({
      ...DEFAULT_SETTINGS,
      ...(settingsQuery.data ?? {}),
    }),
    [settingsQuery.data]
  );

  const [pausedDraft, setPausedDraft] = useState(serverSettings.paused);
  const [maxDailySpendDraft, setMaxDailySpendDraft] = useState(String(serverSettings.max_daily_spend));
  const [sessionWarningDraft, setSessionWarningDraft] = useState(
    String(serverSettings.session_budget_warning_percent)
  );
  const [maxConcurrentDraft, setMaxConcurrentDraft] = useState(String(serverSettings.max_concurrent_jobs));
  const [workflowEngineDraft, setWorkflowEngineDraft] = useState<"legacy" | "langgraph_v1">(
    serverSettings.default_workflow_engine
  );
  const [dualApprovalDraft, setDualApprovalDraft] = useState(serverSettings.dual_approval);
  const [allowVoiceCloningDraft, setAllowVoiceCloningDraft] = useState(serverSettings.allow_voice_cloning);

  useEffect(() => {
    if (!settingsQuery.data) return;
    setPausedDraft(Boolean(settingsQuery.data.paused));
    setMaxDailySpendDraft(String(settingsQuery.data.max_daily_spend ?? 10));
    setSessionWarningDraft(String(settingsQuery.data.session_budget_warning_percent ?? 80));
    setMaxConcurrentDraft(String(settingsQuery.data.max_concurrent_jobs ?? 2));
    setWorkflowEngineDraft(settingsQuery.data.default_workflow_engine ?? "langgraph_v1");
    setDualApprovalDraft(Boolean(settingsQuery.data.dual_approval));
    setAllowVoiceCloningDraft(Boolean(settingsQuery.data.allow_voice_cloning));
  }, [settingsQuery.data]);

  const [notifDraft, setNotifDraft] = useState<NotificationPreferences>(DEFAULT_NOTIFICATIONS);
  useEffect(() => {
    if (notificationsQuery.data) {
      setNotifDraft({ ...DEFAULT_NOTIFICATIONS, ...notificationsQuery.data });
    }
  }, [notificationsQuery.data]);

  // Confirmation modal state
  const [confirmState, setConfirmState] = useState<{
    open: boolean;
    title: string;
    description: string;
    consequence?: string;
    confirmLabel: string;
    destructive?: boolean;
    onConfirm: () => Promise<void> | void;
  }>({
    open: false,
    title: "",
    description: "",
    confirmLabel: "Confirm",
    onConfirm: () => {},
  });

  // Mutations
  const patchSettingsMutation = useMutation({
    mutationFn: (patch: Partial<WorkspaceSettings>) => {
      const payload = {
        paused: patch.paused ?? serverSettings.paused,
        max_concurrent_jobs: patch.max_concurrent_jobs ?? serverSettings.max_concurrent_jobs,
        max_daily_spend: patch.max_daily_spend ?? serverSettings.max_daily_spend,
        session_budget_warning_percent:
          patch.session_budget_warning_percent ?? serverSettings.session_budget_warning_percent,
        dual_approval: patch.dual_approval ?? serverSettings.dual_approval,
        default_workflow_engine: patch.default_workflow_engine ?? serverSettings.default_workflow_engine,
        allow_voice_cloning: patch.allow_voice_cloning ?? serverSettings.allow_voice_cloning,
        agent_model_policy: serverSettings.agent_model_policy ?? null,
        rollout_controls: patch.rollout_controls ?? serverSettings.rollout_controls,
      };
      return request<WorkspaceSettings>("/settings", { method: "PATCH", body: payload });
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.settings(), updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.settingsRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.usageRoot() });
      toast.success("Workspace settings saved.");
    },
  });

  const saveNotifMutation = useMutation({
    mutationFn: (prefs: NotificationPreferences) => updateNotificationSettings(prefs),
    onSuccess: (updated) => {
      queryClient.setQueryData([...queryKeys.notificationsRoot(), "settings"], updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
      toast.success("Notification preferences saved.");
    },
  });

  const [gcReport, setGcReport] = useState<ArtifactGcReport | null>(null);
  const gcMutation = useMutation({
    mutationFn: (dryRun: boolean) =>
      request<ArtifactGcReport>(`/operations/artifacts/gc?dry_run=${dryRun ? "true" : "false"}`, {
        method: "POST",
      }),
    onSuccess: (report) => {
      setGcReport(report);
      void queryClient.invalidateQueries({ queryKey: [...queryKeys.settingsRoot(), "audit"] });
      toast.success(report.dry_run ? "Artifact GC dry-run scan completed." : "Artifact cleanup completed.");
    },
  });

  // Invite member form (RHF + Zod inviteMemberSchema)
  const inviteForm = useForm<InviteFormValues>({
    resolver: zodResolver(inviteMemberSchema),
    defaultValues: {
      email: "",
      password: "",
      roles: ["viewer"],
    },
  });

  const addMemberMutation = useMutation({
    mutationFn: (values: InviteFormValues) =>
      addMember({
        email: values.email.trim(),
        password: values.password,
        roles: values.roles,
      }),
    onSuccess: (added) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.members() });
      void queryClient.invalidateQueries({ queryKey: [...queryKeys.settingsRoot(), "audit"] });
      inviteForm.reset({ email: "", password: "", roles: ["viewer"] });
      toast.success(`Added ${added.email} to workspace.`);
    },
    onError: () => {
      // Clear sensitive temporary password while preserving email & selected roles
      inviteForm.setValue("password", "");
    },
  });

  const [spendingValidationError, setSpendingValidationError] = useState<string | null>(null);
  const [productionValidationError, setProductionValidationError] = useState<string | null>(null);

  if (sessionLoading) {
    return <LoadingState variant="detail" label="Loading studio settings" />;
  }

  const handleSaveWorkspace = () => {
    const changingPause = pausedDraft !== serverSettings.paused;
    const execute = async () => {
      await patchSettingsMutation.mutateAsync({ paused: pausedDraft });
      setConfirmState((prev) => ({ ...prev, open: false }));
    };
    if (changingPause) {
      setConfirmState({
        open: true,
        title: pausedDraft ? "Pause all workspace production?" : "Resume workspace production?",
        description: pausedDraft
          ? "Pausing halts new manual video queues, scheduled Autopilot runs, and publishing actions across the entire workspace."
          : "Resuming allows creators to queue new videos and re-enables scheduled Autopilot triggers.",
        consequence: pausedDraft
          ? "In-flight jobs continue until their next checkpoint or completion, but no new work can start while paused."
          : undefined,
        confirmLabel: pausedDraft ? "Pause workspace" : "Resume workspace",
        destructive: pausedDraft,
        onConfirm: execute,
      });
      return;
    }
    void execute();
  };

  const handleSaveSpending = () => {
    const cap = Number(maxDailySpendDraft);
    const warnPct = Number(sessionWarningDraft);
    if (!Number.isFinite(cap) || cap < 0.01 || cap > 1000) {
      setSpendingValidationError("Daily spend limit must be between $0.01 and $1,000.00 USD.");
      return;
    }
    if (!Number.isInteger(warnPct) || warnPct < 1 || warnPct > 100) {
      setSpendingValidationError("Coding session warning threshold must be a whole percentage from 1% to 100%.");
      return;
    }
    setSpendingValidationError(null);

    const changed =
      cap !== serverSettings.max_daily_spend ||
      warnPct !== serverSettings.session_budget_warning_percent;

    const execute = async () => {
      await patchSettingsMutation.mutateAsync({
        max_daily_spend: cap,
        session_budget_warning_percent: warnPct,
      });
      setConfirmState((prev) => ({ ...prev, open: false }));
    };

    if (changed) {
      setConfirmState({
        open: true,
        title: "Confirm workspace spending limit update",
        description: `Update daily workspace cap from ${formatUsd(serverSettings.max_daily_spend)} to ${formatUsd(
          cap
        )} and session budget warning to ${warnPct}%.`,
        consequence:
          "Raising the daily limit increases maximum daily financial exposure across all workspace members and Autopilot rules.",
        confirmLabel: "Apply spending limits",
        destructive: cap > serverSettings.max_daily_spend,
        onConfirm: execute,
      });
      return;
    }
    void execute();
  };

  const handleSaveProduction = () => {
    const concurrent = Number(maxConcurrentDraft);
    if (!Number.isInteger(concurrent) || concurrent < 1 || concurrent > 8) {
      setProductionValidationError("Maximum concurrent videos must be an integer between 1 and 8.");
      return;
    }
    setProductionValidationError(null);

    const changingDualApproval = dualApprovalDraft !== serverSettings.dual_approval;
    const execute = async () => {
      await patchSettingsMutation.mutateAsync({
        max_concurrent_jobs: concurrent,
        default_workflow_engine: workflowEngineDraft,
        dual_approval: dualApprovalDraft,
        allow_voice_cloning: allowVoiceCloningDraft,
      });
      setConfirmState((prev) => ({ ...prev, open: false }));
    };

    if (changingDualApproval) {
      setConfirmState({
        open: true,
        title: dualApprovalDraft ? "Enable dual reviewer approval?" : "Disable dual reviewer approval?",
        description: dualApprovalDraft
          ? "Videos will require approval from two distinct authorized reviewers before publishing is allowed."
          : "Videos will require only one authorized reviewer approval before publishing.",
        consequence: "Applies immediately to pending and future release checks across this workspace.",
        confirmLabel: dualApprovalDraft ? "Enable dual approval" : "Disable dual approval",
        destructive: !dualApprovalDraft,
        onConfirm: execute,
      });
      return;
    }
    void execute();
  };

  const handleInviteSubmit = inviteForm.handleSubmit((values) => {
    const addingAdmin = values.roles.includes("admin");
    const execute = async () => {
      await addMemberMutation.mutateAsync(values);
      setConfirmState((prev) => ({ ...prev, open: false }));
    };
    if (addingAdmin) {
      setConfirmState({
        open: true,
        title: "Grant workspace administrator role?",
        description: `You are adding ${values.email.trim()} with full Workspace Admin privileges.`,
        consequence:
          "Administrators can manage team members, modify spending caps, inspect usage ledgers, connect API keys, and run artifact cleanup.",
        confirmLabel: "Add administrator",
        destructive: true,
        onConfirm: execute,
      });
      return;
    }
    void execute();
  });

  const watchedRoles = inviteForm.watch("roles");
  const toggleInviteRole = (role: "admin" | "producer" | "reviewer" | "publisher" | "viewer") => {
    const current = inviteForm.getValues("roles");
    const next = current.includes(role) ? current.filter((r) => r !== role) : [...current, role];
    inviteForm.setValue("roles", next, { shouldValidate: true });
  };

  const capData = capacityQuery.data;
  const presetsList = presetsQuery.data ?? [];

  let content: ReactNode = null;

  if (activeCategory === "workspace") {
    content = !isAdmin ? (
      <AdminGateNotice sectionTitle="Workspace settings" />
    ) : settingsQuery.isPending ? (
      <LoadingState variant="detail" label="Loading workspace settings" />
    ) : settingsQuery.isError ? (
      <ErrorState error={settingsQuery.error} onRetry={() => void settingsQuery.refetch()} />
    ) : (
      <Surface padded="lg" className="space-y-6">
        <ScopeHeader
          title="Workspace"
          description="Control workspace identity and global pause state for video production."
          scopeLabel="Workspace-wide"
          scopeIntent="brand"
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField
            label="Workspace name"
            helper="Display name for this production workspace (provisioned by workspace slug)."
          >
            {({ id }) => <Input id={id} value={identity?.workspace_name ?? "Studio"} readOnly disabled />}
          </FormField>
          <FormField label="Workspace ID" helper="Used to scope workspace resources and member sessions.">
            {({ id }) => (
              <Input
                id={id}
                value={(identity as { workspace?: string } | null)?.workspace ?? identity?.workspace_id ?? "studio"}
                readOnly
                disabled
              />
            )}
          </FormField>
        </div>

        <Surface
          padded="md"
          className={
            pausedDraft
              ? "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
              : "border-[var(--color-border)] bg-[var(--color-surface-subtle)]"
          }
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="text-[15px] font-semibold text-[var(--color-text)]">
                  Pause new workspace work
                </span>
                <Badge intent={pausedDraft ? "attention" : "success"}>
                  {pausedDraft ? "Paused" : "Active"}
                </Badge>
              </div>
              <p className="text-[13px] text-[var(--color-text-muted)]">
                When paused, no new manual creations, Autopilot rules, or publishing submissions can start. Active
                builds finish or checkpoint cleanly.
              </p>
            </div>
            <Switch
              aria-label="Pause new workspace work"
              checked={pausedDraft}
              onCheckedChange={setPausedDraft}
            />
          </div>
          {pausedDraft ? (
            <div className="mt-3 flex items-start gap-2 rounded-[8px] border border-[var(--color-border-warning)] bg-white/80 p-2.5 text-[12px] text-[var(--color-warning-ink)]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                Production is flagged to pause. Saving this change immediately blocks new job queuing across the team.
              </span>
            </div>
          ) : null}
        </Surface>

        {patchSettingsMutation.isError ? <ErrorState error={patchSettingsMutation.error} /> : null}

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] pt-4">
          <Button
            type="button"
            variant="outline"
            disabled={patchSettingsMutation.isPending || pausedDraft === serverSettings.paused}
            onClick={() => setPausedDraft(serverSettings.paused)}
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Reset</span>
          </Button>
          <Button
            type="button"
            variant="primary"
            pending={patchSettingsMutation.isPending}
            pendingText="Saving..."
            onClick={handleSaveWorkspace}
          >
            <Save className="h-4 w-4" aria-hidden="true" />
            <span>Save workspace settings</span>
          </Button>
        </div>
      </Surface>
    );
  } else if (activeCategory === "team") {
    content = !isAdmin ? (
      <AdminGateNotice sectionTitle="Team & access" />
    ) : (
      <div className="space-y-6">
        <Surface padded="lg" className="space-y-5">
          <ScopeHeader
            title="Team & access"
            description="Review current workspace members and invite new collaborators with explicit role permissions."
            scopeLabel="Workspace-wide"
            scopeIntent="brand"
          />

          <div>
            <SectionHeader
              title="Current members"
              description="Workspace access is enforced server-side on every API route."
            />
            {membersQuery.isPending ? (
              <LoadingState variant="rows" count={3} label="Loading workspace members" />
            ) : membersQuery.isError ? (
              <ErrorState error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />
            ) : !membersQuery.data?.length ? (
              <EmptyState
                compact
                title="No workspace members listed"
                description="Use the invite form below to provision a workspace collaborator."
              />
            ) : (
              <div className="overflow-x-auto rounded-[8px] border border-[var(--color-border)]">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                      <th scope="col" className="px-3 py-2.5 font-semibold">
                        Member email
                      </th>
                      <th scope="col" className="px-3 py-2.5 font-semibold">
                        Role summary
                      </th>
                      <th scope="col" className="px-3 py-2.5 font-semibold">
                        Assigned roles
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {membersQuery.data.map((member: Identity) => (
                      <tr key={member.id}>
                        <th scope="row" className="px-3 py-2.5 font-medium text-[var(--color-text)]">
                          <span>{member.email}</span>
                          {member.id === identity?.id ? (
                            <Badge intent="brand" className="ml-2">
                              You
                            </Badge>
                          ) : null}
                        </th>
                        <td className="px-3 py-2.5 text-[var(--color-text-muted)]">
                          {roleSummaryLabel(member.roles)}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="flex flex-wrap gap-1.5">
                            {member.roles.map((r) => (
                              <Badge key={r} intent={r === "admin" ? "attention" : "neutral"}>
                                {words(r)}
                              </Badge>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Surface>

        <Surface padded="lg" className="space-y-5">
          <div className="flex items-center gap-2 border-b border-[var(--color-border)] pb-3">
            <UserPlus className="h-5 w-5 text-[var(--color-primary)]" aria-hidden="true" />
            <div>
              <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Invite workspace member</h3>
              <p className="text-[13px] text-[var(--color-text-muted)]">
                Assign least-privilege roles. Granting Workspace Admin requires confirmation.
              </p>
            </div>
          </div>

          <form onSubmit={handleInviteSubmit} noValidate className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <FormField label="Member email" error={inviteForm.formState.errors.email?.message}>
                {({ id, describedBy, hasError }) => (
                  <Input
                    id={id}
                    type="email"
                    autoComplete="off"
                    maxLength={254}
                    placeholder="collaborator@company.com"
                    aria-describedby={describedBy}
                    hasError={hasError}
                    {...inviteForm.register("email")}
                  />
                )}
              </FormField>
              <FormField
                label="Initial password"
                helper="Temporary password must be at least 14 characters for server acceptance."
                error={inviteForm.formState.errors.password?.message}
              >
                {({ id, describedBy, hasError }) => (
                  <Input
                    id={id}
                    type="password"
                    autoComplete="new-password"
                    minLength={14}
                    maxLength={256}
                    aria-describedby={describedBy}
                    hasError={hasError}
                    {...inviteForm.register("password")}
                  />
                )}
              </FormField>
            </div>

            <fieldset className="rounded-[8px] border border-[var(--color-border)] p-3">
              <legend className="px-1 text-[13px] font-semibold text-[var(--color-text)]">Workspace roles</legend>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {WORKSPACE_ROLES.map((role) => (
                  <label
                    key={role.id}
                    className="flex items-start gap-2.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2.5 text-[13px] cursor-pointer hover:border-[var(--color-primary)]"
                  >
                    <input
                      type="checkbox"
                      checked={watchedRoles.includes(role.id)}
                      onChange={() => toggleInviteRole(role.id)}
                      className="mt-0.5"
                    />
                    <span>
                      <span className="block font-medium text-[var(--color-text)]">{role.label}</span>
                      <span className="block text-[12px] text-[var(--color-text-muted)]">{role.summary}</span>
                    </span>
                  </label>
                ))}
              </div>
              {inviteForm.formState.errors.roles?.message ? (
                <p role="alert" className="mt-2 text-[13px] font-medium text-[var(--color-danger-ink)]">
                  {inviteForm.formState.errors.roles.message}
                </p>
              ) : null}
            </fieldset>

            {addMemberMutation.isError ? <ErrorState error={addMemberMutation.error} /> : null}

            <div className="flex flex-wrap items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={addMemberMutation.isPending}
                onClick={() => inviteForm.reset({ email: "", password: "", roles: ["viewer"] })}
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                <span>Reset</span>
              </Button>
              <Button
                type="submit"
                variant="primary"
                pending={addMemberMutation.isPending}
                pendingText="Adding member..."
              >
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                <span>Add member</span>
              </Button>
            </div>
          </form>
        </Surface>
      </div>
    );
  } else if (activeCategory === "spending") {
    content = !isAdmin ? (
      <AdminGateNotice sectionTitle="Spending limits" />
    ) : settingsQuery.isPending ? (
      <LoadingState variant="detail" label="Loading spending limits" />
    ) : settingsQuery.isError ? (
      <ErrorState error={settingsQuery.error} onRetry={() => void settingsQuery.refetch()} />
    ) : (
      <Surface padded="lg" className="space-y-6">
        <ScopeHeader
          title="Spending limits"
          description="Set hard daily budget caps (UTC reset) and coding session warning thresholds."
          scopeLabel="Workspace-wide"
          scopeIntent="brand"
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField
            label="Daily spend limit (USD)"
            helper="Maximum cumulative reservations + actual spend per UTC day ($0.01 – $1,000.00)."
          >
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={0.01}
                max={1000}
                step="0.01"
                value={maxDailySpendDraft}
                onChange={(e) => setMaxDailySpendDraft(e.target.value)}
              />
            )}
          </FormField>
          <FormField
            label="Coding session budget warning (%)"
            helper="Warn operators when an autonomous coding session reaches this percentage of its cap (1–100%)."
          >
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={100}
                step={1}
                value={sessionWarningDraft}
                onChange={(e) => setSessionWarningDraft(e.target.value)}
              />
            )}
          </FormField>
        </div>

        <Surface muted padded="sm" className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-[13px] text-[var(--color-text-muted)]">
            Need to change default Stage 1 research or Stage 2 coding agent models? Configure workspace model defaults in
            Connections.
          </div>
          <Link to="/connections/ai">
            <Button variant="outline" size="sm" className="bg-white">
              Manage AI model defaults
            </Button>
          </Link>
        </Surface>

        {spendingValidationError ? (
          <p role="alert" className="text-[13px] font-medium text-[var(--color-danger-ink)]">
            {spendingValidationError}
          </p>
        ) : null}
        {patchSettingsMutation.isError ? <ErrorState error={patchSettingsMutation.error} /> : null}

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] pt-4">
          <Button
            type="button"
            variant="outline"
            disabled={patchSettingsMutation.isPending}
            onClick={() => {
              setSpendingValidationError(null);
              setMaxDailySpendDraft(String(serverSettings.max_daily_spend));
              setSessionWarningDraft(String(serverSettings.session_budget_warning_percent));
            }}
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Reset</span>
          </Button>
          <Button
            type="button"
            variant="primary"
            pending={patchSettingsMutation.isPending}
            pendingText="Saving..."
            onClick={handleSaveSpending}
          >
            <Save className="h-4 w-4" aria-hidden="true" />
            <span>Save spending limits</span>
          </Button>
        </div>
      </Surface>
    );
  } else if (activeCategory === "production") {
    content = !isAdmin ? (
      <AdminGateNotice sectionTitle="Production defaults" />
    ) : settingsQuery.isPending ? (
      <LoadingState variant="detail" label="Loading production defaults" />
    ) : settingsQuery.isError ? (
      <ErrorState error={settingsQuery.error} onRetry={() => void settingsQuery.refetch()} />
    ) : (
      <div className="space-y-6">
        <Surface padded="lg" className="space-y-6">
          <ScopeHeader
            title="Production defaults"
            description="Configure default orchestration engine, concurrency limits, reviewer policy, and voice cloning guardrails."
            scopeLabel="Applies to future videos"
            scopeIntent="info"
          />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField
              label="Maximum videos processed at once"
              helper="Caps simultaneous active builds in this workspace (1–8). Raising concurrency shares host CPU/memory and external provider rate limits, so queue throughput depends on global worker slots and provider latency rather than fixed render speed guarantees."
            >
              {({ id }) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  max={8}
                  step={1}
                  value={maxConcurrentDraft}
                  onChange={(e) => setMaxConcurrentDraft(e.target.value)}
                />
              )}
            </FormField>

            <FormField
              label="Default workflow engine"
              helper="Applies to newly queued videos unless overridden per job. In-flight jobs retain their enqueue-time engine."
            >
              {({ id }) => (
                <SelectNative
                  id={id}
                  value={workflowEngineDraft}
                  onChange={(e) => setWorkflowEngineDraft(e.target.value as "legacy" | "langgraph_v1")}
                >
                  <option value="langgraph_v1">LangGraph v1 (Multi-agent orchestration)</option>
                  <option value="legacy">Legacy pipeline</option>
                </SelectNative>
              )}
            </FormField>
          </div>

          <div className="space-y-3">
            <Surface padded="sm" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-0.5">
                <span className="text-[14px] font-semibold text-[var(--color-text)]">
                  Require two authorized reviewers (dual approval)
                </span>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Enforces sign-off from two separate reviewers before any video version can be published.
                </p>
              </div>
              <Switch
                aria-label="Require two authorized reviewers"
                checked={dualApprovalDraft}
                onCheckedChange={setDualApprovalDraft}
              />
            </Surface>

            <Surface
              padded="sm"
              className="space-y-2 border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-0.5">
                  <span className="text-[14px] font-semibold text-[var(--color-text)]">
                    Allow consent-verified identifiable voice cloning
                  </span>
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Permits administrators to register custom cloned voices when explicit written speaker consent and
                    rights declarations are recorded.
                  </p>
                </div>
                <Switch
                  aria-label="Allow consent-verified identifiable voice cloning"
                  checked={allowVoiceCloningDraft}
                  onCheckedChange={setAllowVoiceCloningDraft}
                />
              </div>
              <div className="flex items-start gap-2 rounded-[6px] border border-[var(--color-border-warning)] bg-white/80 p-2 text-[12px] text-[var(--color-warning-ink)]">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Rights notice: Voice replication remains subject to individual consent verification and revocation
                  controls. Never upload third-party audio without documented permission.
                </span>
              </div>
            </Surface>
          </div>

          <details className="space-y-3">
            <summary>Creative workflow rollout</summary>
            <form key={JSON.stringify(serverSettings.rollout_controls)} className="space-y-3" onSubmit={(event) => {
              event.preventDefault();
              const values = new FormData(event.currentTarget);
              patchSettingsMutation.mutate({ rollout_controls: {
                workflow_canary_percent: Number(values.get("canary")),
                default_storyboard_wire_version: values.get("storyboard") === "1.0" ? "1.0" : "2.0",
                max_repair_cycles_cap: Number(values.get("repairs")),
                enable_creative_critic_rollout: values.has("critic"),
                enable_scene_parallel_rollout: values.has("parallel"),
                enable_agent_editor_rollout: values.has("editor"),
                blocked_feature_flags: (serverSettings.rollout_controls ?? defaultRollout).blocked_feature_flags,
              } });
            }}>
              <label className="block">V2 rollout percentage <Input name="canary" type="number" min={0} max={100} required
                defaultValue={(serverSettings.rollout_controls ?? defaultRollout).workflow_canary_percent} /></label>
              <label className="block">Storyboard version <SelectNative name="storyboard"
                defaultValue={(serverSettings.rollout_controls ?? defaultRollout).default_storyboard_wire_version}>
                <option value="1.0">1.0</option><option value="2.0">2.0</option>
              </SelectNative></label>
              <label className="block">Maximum repair cycles <Input name="repairs" type="number" min={0} max={3} required
                defaultValue={(serverSettings.rollout_controls ?? defaultRollout).max_repair_cycles_cap} /></label>
              <label className="block"><input name="critic" type="checkbox" defaultChecked={serverSettings.rollout_controls?.enable_creative_critic_rollout} /> Enable creative critic rollout</label>
              <label className="block"><input name="parallel" type="checkbox" defaultChecked={serverSettings.rollout_controls?.enable_scene_parallel_rollout} /> Enable scene-parallel rollout</label>
              <label className="block"><input name="editor" type="checkbox" defaultChecked={serverSettings.rollout_controls?.enable_agent_editor_rollout} /> Enable agent editor rollout</label>
              <Button type="submit" pending={patchSettingsMutation.isPending}>Save rollout settings</Button>
            </form>
          </details>

          {productionValidationError ? (
            <p role="alert" className="text-[13px] font-medium text-[var(--color-danger-ink)]">
              {productionValidationError}
            </p>
          ) : null}
          {patchSettingsMutation.isError ? <ErrorState error={patchSettingsMutation.error} /> : null}

          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] pt-4">
            <Button
              type="button"
              variant="outline"
              disabled={patchSettingsMutation.isPending}
              onClick={() => {
                setProductionValidationError(null);
                setMaxConcurrentDraft(String(serverSettings.max_concurrent_jobs));
                setWorkflowEngineDraft(serverSettings.default_workflow_engine);
                setDualApprovalDraft(serverSettings.dual_approval);
                setAllowVoiceCloningDraft(serverSettings.allow_voice_cloning);
              }}
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span>Reset</span>
            </Button>
            <Button
              type="button"
              variant="primary"
              pending={patchSettingsMutation.isPending}
              pendingText="Saving..."
              onClick={handleSaveProduction}
            >
              <Save className="h-4 w-4" aria-hidden="true" />
              <span>Save production defaults</span>
            </Button>
          </div>
        </Surface>

        <Surface padded="lg" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Saved production presets</h3>
              <p className="text-[13px] text-[var(--color-text-muted)]">
                Reusable video configurations saved by creators for Create video and Autopilot rules.
              </p>
            </div>
            <Link to="/create">
              <Button variant="outline" size="sm">
                Manage presets in Create video
              </Button>
            </Link>
          </div>
          {presetsQuery.isPending ? (
            <LoadingState variant="rows" count={2} label="Loading saved production presets" />
          ) : presetsQuery.isError ? (
            <ErrorState error={presetsQuery.error} />
          ) : presetsList.length === 0 ? (
            <EmptyState
              compact
              title="No saved production presets"
              description="Save a production configuration from Create video or the Autopilot rule editor to reuse it here."
            />
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {presetsList.map((preset) => (
                <div
                  key={preset.id}
                  className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--color-text)]">{preset.name}</span>
                    <Badge intent="neutral">{words(preset.video.generation.preset)}</Badge>
                  </div>
                  <p className="flex flex-wrap gap-x-2 mt-1 text-[12px] text-[var(--color-text-muted)]">
                    <span>Style: {words(preset.video.style_id)}</span>
                    <span>{preset.video.target_duration_seconds}s</span>
                    <span>Cap {formatUsd(preset.video.generation.max_cost)}</span>
                  </p>
                </div>
              ))}
            </div>
          )}
        </Surface>
      </div>
    );
  } else if (activeCategory === "notifications") {
    content = notificationsQuery.isPending ? (
      <LoadingState variant="rows" count={4} label="Loading notification preferences" />
    ) : notificationsQuery.isError ? (
      <ErrorState error={notificationsQuery.error} onRetry={() => void notificationsQuery.refetch()} />
    ) : (
      <Surface padded="lg" className="space-y-6">
        <ScopeHeader
          title="Notifications"
          description="Choose which production alerts appear in your inbox, whether toast banners appear, and whether gentle chimes play."
          scopeLabel="Personal preference"
          scopeIntent="info"
        />

        <div className="divide-y divide-[var(--color-border)] rounded-[8px] border border-[var(--color-border)]">
          {NOTIFICATION_ITEMS.map((item) => {
            const checked = Boolean(notifDraft[item.key]);
            return (
              <div
                key={item.key}
                className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <label
                    htmlFor={`notif-switch-${item.key}`}
                    className="block text-[14px] font-medium text-[var(--color-text)] cursor-pointer"
                  >
                    {item.label}
                  </label>
                  <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">{item.description}</p>
                </div>
                <Switch
                  id={`notif-switch-${item.key}`}
                  aria-label={item.label}
                  checked={checked}
                  onCheckedChange={(val) =>
                    setNotifDraft((prev) => ({
                      ...prev,
                      [item.key]: val,
                    }))
                  }
                />
              </div>
            );
          })}
        </div>

        {saveNotifMutation.isError ? <ErrorState error={saveNotifMutation.error} /> : null}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--color-border)] pt-4">
          <Link to="/notifications" className="text-[13px] font-medium text-[var(--color-primary-ink)] hover:underline">
            Open notifications inbox
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={saveNotifMutation.isPending}
              onClick={() =>
                setNotifDraft({ ...DEFAULT_NOTIFICATIONS, ...(notificationsQuery.data ?? {}) })
              }
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span>Reset</span>
            </Button>
            <Button
              type="button"
              variant="primary"
              pending={saveNotifMutation.isPending}
              pendingText="Saving preferences..."
              onClick={() => saveNotifMutation.mutate(notifDraft)}
            >
              <Save className="h-4 w-4" aria-hidden="true" />
              <span>Save notification preferences</span>
            </Button>
          </div>
        </div>
      </Surface>
    );
  } else if (activeCategory === "diagnostics") {
    content = !isAdmin ? (
      <AdminGateNotice sectionTitle="Advanced diagnostics" />
    ) : (
      <div className="space-y-6">
        <Surface padded="lg" className="space-y-5">
          <ScopeHeader
            title="Advanced diagnostics"
            description="System health readiness, live worker leases and render slots, orphan artifact garbage collection, and audit history."
            scopeLabel="Operator / Admin only"
            scopeIntent="attention"
          />

          <div className="space-y-3">
            <SectionHeader
              title="System & renderer readiness"
              description="Database reachability, artifact store, FFmpeg tools, and isolated renderer status."
            />
            {healthQuery.isPending ? (
              <LoadingState variant="rows" count={2} label="Checking system health" />
            ) : healthQuery.isError ? (
              <ErrorState error={healthQuery.error} onRetry={() => void healthQuery.refetch()} />
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <StatCard
                  label="Control plane"
                  value={String(healthQuery.data?.status ?? "unknown").toUpperCase()}
                  intent={healthQuery.data?.status === "ready" ? "success" : "attention"}
                  detail={`DB: ${String(healthQuery.data?.database ?? "—")} · FFmpeg: ${
                    healthQuery.data?.ffmpeg ? "ready" : "missing"
                  }`}
                />
                <StatCard
                  label="Storage & secrets"
                  value={String(healthQuery.data?.storage ?? "—")}
                  detail={`Secret key configured: ${healthQuery.data?.secret_store_set ? "Yes" : "No"}`}
                />
                <StatCard
                  label="Isolated renderer"
                  value={String(
                    renderHealthQuery.data?.status ??
                      (renderHealthQuery.isError ? "unavailable" : "checking")
                  ).toUpperCase()}
                  intent={renderHealthQuery.data?.status === "ready" ? "success" : "attention"}
                  detail={`Boundary: ${String(renderHealthQuery.data?.execution_boundary ?? "—")}`}
                />
                <StatCard
                  label="Renderer profiles"
                  value={`Web: ${renderHealthQuery.data?.web_canvas_ready ? "OK" : "Off"} · Py: ${
                    renderHealthQuery.data?.python_frame_ready ? "OK" : "Off"
                  }`}
                  detail="Sandboxed source execution profiles"
                />
              </div>
            )}
          </div>

          <div className="space-y-3 border-t border-[var(--color-border)] pt-5">
            <SectionHeader
              title="Live capacity & worker leases"
              description="Active job leases, render slots, scene workers, and in-flight budget exposure."
            />
            {capacityQuery.isPending ? (
              <LoadingState variant="rows" count={2} label="Loading worker capacity" />
            ) : capacityQuery.isError ? (
              <ErrorState error={capacityQuery.error} onRetry={() => void capacityQuery.refetch()} />
            ) : capData ? (
              <div className="space-y-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <StatCard
                    label="Videos running now"
                    value={`${capData.workspace_active_jobs} / ${capData.workspace_max_concurrent_jobs}`}
                    detail={`${capData.workspace_queued_jobs} waiting in queue`}
                  />
                  <StatCard
                    label="Render slots in use"
                    value={`${capData.active_render_leases} / ${capData.max_render_concurrency}`}
                    detail={`${capData.active_scene_tasks} active scene workers`}
                  />
                  <StatCard
                    label="Active budget held"
                    value={formatUsd(capData.in_flight_budget_exposure_usd)}
                    detail={`${capData.pending_publications} pending pub(s) · ${capData.pending_outbox_messages} outbox`}
                  />
                  <StatCard
                    label="Global system capacity"
                    value={`${capData.global_active_jobs} / ${capData.global_max_jobs}`}
                    detail={`${capData.host_cpu_count} host CPU(s)`}
                  />
                </div>

                {capData.queue.length > 0 ? (
                  <div className="overflow-x-auto rounded-[8px] border border-[var(--color-border)]">
                    <table className="w-full border-collapse text-left text-[13px]">
                      <thead>
                        <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                          <th scope="col" className="px-3 py-2 font-semibold">
                            Video job
                          </th>
                          <th scope="col" className="px-3 py-2 font-semibold">
                            Status
                          </th>
                          <th scope="col" className="px-3 py-2 font-semibold">
                            Lease / queue position
                          </th>
                          <th scope="col" className="px-3 py-2 font-semibold">
                            Budget hold
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--color-border)]">
                        {capData.queue.map((q) => (
                          <tr key={q.job_id}>
                            <th scope="row" className="px-3 py-2 font-medium">
                              <Link
                                to={`/videos/${encodeURIComponent(q.job_id)}`}
                                className="text-[var(--color-primary-ink)] hover:underline"
                              >
                                {q.topic}
                              </Link>
                            </th>
                            <td className="px-3 py-2">
                              <StatusBadge status={q.status} short />
                            </td>
                            <td className="px-3 py-2 text-[var(--color-text-muted)]">
                              {q.leased ? "Leased / Running" : q.queue_position ?? "—"}
                            </td>
                            <td className="tabular-nums px-3 py-2 font-medium">{formatUsd(q.reserved_usd)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    No active or queued worker leases right now.
                  </p>
                )}
              </div>
            ) : null}
          </div>

          <div className="space-y-3 border-t border-[var(--color-border)] pt-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
                  Artifact garbage collection &amp; quarantine
                </h3>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Inspect unreferenced objects past grace windows before quarantining or deleting expired work folders.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  pending={gcMutation.isPending && gcMutation.variables === true}
                  pendingText="Scanning..."
                  onClick={() => gcMutation.mutate(true)}
                >
                  <HardDrive className="h-4 w-4" aria-hidden="true" />
                  <span>Run GC dry-run</span>
                </Button>
                <Button
                  type="button"
                  variant="dangerOutline"
                  size="sm"
                  pending={gcMutation.isPending && gcMutation.variables === false}
                  pendingText="Cleaning..."
                  onClick={() =>
                    setConfirmState({
                      open: true,
                      title: "Quarantine & clean orphan artifacts?",
                      description:
                        "Runs two-pass artifact garbage collection, quarantining unreferenced blobs past grace period and purging expired work directories.",
                      consequence:
                        "Quarantined objects become eligible for deletion after their quarantine window unless re-referenced.",
                      confirmLabel: "Run artifact cleanup",
                      destructive: true,
                      onConfirm: async () => {
                        await gcMutation.mutateAsync(false);
                        setConfirmState((prev) => ({ ...prev, open: false }));
                      },
                    })
                  }
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                  <span>Clean orphan artifacts</span>
                </Button>
              </div>
            </div>

            {gcMutation.isError ? <ErrorState error={gcMutation.error} /> : null}

            {gcReport ? (
              <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge intent={gcReport.dry_run ? "info" : "attention"}>
                    {gcReport.dry_run ? "Dry-run preview (no files modified)" : "Cleanup executed"}
                  </Badge>
                  <span className="text-[12px] text-[var(--color-text-muted)]">
                    Checked {formatDateTime(gcReport.checked_at)}
                  </span>
                </div>
                <dl className="grid grid-cols-2 gap-3 text-[13px] sm:grid-cols-4">
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Scanned objects</dt>
                    <dd className="tabular-nums font-semibold">{gcReport.scanned_objects}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Orphan candidates</dt>
                    <dd className="tabular-nums font-semibold">{gcReport.orphan_candidates.length}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Quarantined / Deleted</dt>
                    <dd className="tabular-nums font-semibold">
                      {gcReport.quarantined.length} / {gcReport.deleted.length}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Reclaimed space</dt>
                    <dd className="tabular-nums font-semibold">{formatBytes(gcReport.reclaimed_bytes)}</dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </div>

          <div className="space-y-3 border-t border-[var(--color-border)] pt-5">
            <SectionHeader
              title="Audit log"
              description="Recent workspace security, settings, member, and operational events."
            />
            {auditQuery.isPending ? (
              <LoadingState variant="rows" count={3} label="Loading audit log" />
            ) : auditQuery.isError ? (
              <ErrorState error={auditQuery.error} />
            ) : !auditQuery.data?.length ? (
              <EmptyState
                compact
                title="No recorded audit events"
                description="Audit records appear as workspace settings, members, and jobs are updated."
              />
            ) : (
              <div className="overflow-x-auto rounded-[8px] border border-[var(--color-border)]">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Action
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Actor
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Subject
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Time
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {auditQuery.data.slice(0, 30).map((entry) => (
                      <tr key={entry.id}>
                        <th scope="row" className="px-3 py-2 font-medium text-[var(--color-text)]">
                          {words(entry.action ?? "recorded_action")}
                        </th>
                        <td className="px-3 py-2 font-mono text-[12px] text-[var(--color-text-muted)]">
                          {entry.actor_id ?? "—"}
                        </td>
                        <td className="px-3 py-2 font-mono text-[12px] text-[var(--color-text-muted)]">
                          {entry.subject ?? "—"}
                        </td>
                        <td className="px-3 py-2 whitespace-nowrap text-[var(--color-text-muted)]">
                          {formatDateTime(entry.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <DiagnosticsPanel
            title="Raw system & operations JSON"
            description="Complete unredacted readiness, worker capacity, GC, settings, and audit payloads."
            data={{
              health: healthQuery.data ?? null,
              renderHealth: renderHealthQuery.data ?? null,
              capacity: capData ?? null,
              settings: settingsQuery.data ?? null,
              gcReport,
              auditSample: auditQuery.data?.slice(0, 20) ?? [],
            }}
          />
        </Surface>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        subtitle="Manage workspace rules, team access, spending caps, production defaults, personal notifications, and diagnostics."
        meta={
          <Badge intent="neutral">
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{identity?.workspace_name ?? "Workspace"}</span>
          </Badge>
        }
      />

      {/* Mobile / tablet category selector */}
      <div className="lg:hidden">
        <FormField label="Settings category">
          {({ id }) => (
            <SelectNative
              id={id}
              aria-label="Settings category"
              value={activeCategory}
              onChange={(e) => setCategory(e.target.value as SettingsCategory)}
            >
              {categories.map((cat) => (
                <option key={cat.id} value={cat.id}>
                  {cat.label}
                </option>
              ))}
            </SelectNative>
          )}
        </FormField>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
        {/* Desktop left category directory */}
        <nav aria-label="Settings categories" className="hidden lg:block">
          <Surface padded="sm" className="sticky top-22 space-y-1">
            {categories.map((cat) => {
              const Icon = cat.icon;
              const isSelected = activeCategory === cat.id;
              return (
                <button
                  key={cat.id}
                  type="button"
                  aria-current={isSelected ? "page" : undefined}
                  onClick={() => setCategory(cat.id)}
                  className={`flex min-h-[42px] w-full items-center justify-between gap-2 rounded-[8px] px-3 py-2 text-left text-[14px] font-medium transition-colors cursor-pointer ${
                    isSelected
                      ? "border border-[var(--color-border-brand)] bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)]"
                      : "border border-transparent text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{cat.label}</span>
                  </span>
                </button>
              );
            })}
          </Surface>
        </nav>

        <div className="min-w-0">{content}</div>
      </div>

      <ConfirmAction
        open={confirmState.open}
        onOpenChange={(open) => setConfirmState((prev) => ({ ...prev, open }))}
        title={confirmState.title}
        description={confirmState.description}
        consequence={confirmState.consequence}
        confirmLabel={confirmState.confirmLabel}
        destructive={confirmState.destructive}
        pending={
          patchSettingsMutation.isPending || addMemberMutation.isPending || gcMutation.isPending
        }
        onConfirm={confirmState.onConfirm}
      />
    </div>
  );
}
