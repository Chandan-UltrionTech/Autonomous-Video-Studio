import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Coins,
  Film,
  Images,
  Layers,
  Music,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Video,
  Wand2,
} from "lucide-react";
import { toast } from "sonner";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { InlineRename } from "../../design-system/components/InlineRename";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import { VideoCard } from "../../design-system/patterns/VideoCard";
import { DirectVideoGeneratorPanel, HybridEditorPanel } from "../../editor";
import {
  deleteProjectMedia,
  listVideosPage,
  renameProject,
  renameVideo,
  request,
  safeMedia,
  type CreativeProject,
  type ProjectSummary,
  type ReferenceAsset,
  type SpeakerCastEntry,
  type VoiceConfiguration,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { presentStyleLabel, STYLE_LABELS } from "../../lib/status-presentation";
import { formatCents, formatDate, formatRelativeTime } from "../../lib/time";
import { ProjectReferences } from "../../references";
import { VoiceBrowserPanel } from "../../voice-browser";

const PAGE_SIZE = 24;

type ProjectTab = "overview" | "videos" | "references" | "settings";
type OutputFormat = "9:16" | "16:9" | "1:1";

const OUTPUT_FORMAT_OPTIONS: Array<{ value: OutputFormat; label: string }> = [
  { value: "9:16", label: "9:16 Vertical (Shorts / Reels)" },
  { value: "16:9", label: "16:9 Widescreen (YouTube)" },
  { value: "1:1", label: "1:1 Square" },
];

interface SettingsDraft {
  brief: string;
  audience: string;
  language: string;
  style_id: string;
  output_format: OutputFormat;
  budget_usd: string;
  voice_config: VoiceConfiguration | null;
  speaker_cast: Record<string, SpeakerCastEntry>;
}

function draftFromProject(project: ProjectSummary): SettingsDraft {
  const firstFmt: string | undefined = project.output_formats?.[0];
  const outputFormat: OutputFormat =
    firstFmt === "16:9" || firstFmt === "1:1" || firstFmt === "9:16" ? firstFmt : "9:16";
  return {
    brief: project.brief ?? "",
    audience: project.audience ?? "General audience",
    language: project.language ?? "en",
    style_id: project.style_id ?? "motion_graphics",
    output_format: outputFormat,
    budget_usd:
      project.budget_cents != null && project.budget_cents > 0
        ? (project.budget_cents / 100).toString()
        : "",
    voice_config: project.voice_config ?? null,
    speaker_cast: project.speaker_cast ?? {},
  };
}

function normalizeTab(rawTab: string | null, rawView: string | null): ProjectTab {
  if (rawTab === "videos" || rawTab === "references" || rawTab === "settings") {
    return rawTab;
  }
  if (rawView === "editor") return "settings";
  return "overview";
}

function ReferenceThumbTile({ asset }: { asset: ReferenceAsset }) {
  const [errored, setErrored] = useState(false);
  const src = !errored ? safeMedia(asset.url) : undefined;
  const isImage = !asset.mime || asset.mime.startsWith("image/");

  return (
    <div className="flex flex-col overflow-hidden rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)]">
      <div className="flex aspect-video items-center justify-center bg-[var(--color-surface-muted)]">
        {src && isImage ? (
          <img
            src={src}
            alt={asset.label}
            loading="lazy"
            onError={() => setErrored(true)}
            className="h-full w-full object-cover"
          />
        ) : asset.mime?.startsWith("video/") ? (
          <Video className="h-5 w-5 text-[var(--color-primary)]/75" aria-hidden="true" />
        ) : asset.mime?.startsWith("audio/") ? (
          <Music className="h-5 w-5 text-[var(--color-primary)]/75" aria-hidden="true" />
        ) : (
          <Images className="h-5 w-5 text-[var(--color-primary)]/75" aria-hidden="true" />
        )}
      </div>
      <div className="p-2">
        <p className="truncate text-[12px] font-medium text-[var(--color-text)]" title={asset.label}>
          {asset.label}
        </p>
        <p className="truncate text-[11px] text-[var(--color-text-muted)]">
          {asset.rights === "authorized_reuse" ? "Reuse authorized" : "Inspiration only"}
        </p>
      </div>
    </div>
  );
}

export function ProjectDetailPage() {
  const { id = "" } = useParams<{ id: string }>();
  const { identity } = useSession();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const canProduce = hasCapability(identity, "produce");
  const canAdmin = hasCapability(identity, "admin");

  const activeTab = normalizeTab(searchParams.get("tab"), searchParams.get("view"));
  const parsedOffset = Number.parseInt(searchParams.get("offset") ?? "0", 10);
  const videoOffset = Number.isFinite(parsedOffset) && parsedOffset > 0 ? parsedOffset : 0;

  const [draft, setDraft] = useState<SettingsDraft | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ language?: string; budget_usd?: string }>({});
  const [savedConfirmation, setSavedConfirmation] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<ReferenceAsset | null>(null);
  const [deleteError, setDeleteError] = useState<unknown>(null);

  const [activeTool, setActiveTool] = useState<"none" | "direct" | "editor">(() =>
    searchParams.get("view") === "editor" ? "editor" : "none"
  );
  const [selectedToolJobId, setSelectedToolJobId] = useState<string>("");

  const projectQuery = useQuery({
    queryKey: queryKeys.project(id),
    queryFn: () => request<ProjectSummary>(`/projects/${encodeURIComponent(id)}`),
    enabled: Boolean(id),
  });

  const mediaQuery = useQuery({
    queryKey: queryKeys.projectMedia(id),
    queryFn: () =>
      request<{ assets: ReferenceAsset[]; upload_ready: boolean }>(
        `/projects/${encodeURIComponent(id)}/media`
      ),
    enabled: Boolean(id),
    staleTime: 0,
  });

  const videosQuery = useQuery({
    queryKey: queryKeys.videos({ project_id: id, limit: PAGE_SIZE, offset: videoOffset }),
    queryFn: () => listVideosPage({ project_id: id, limit: PAGE_SIZE, offset: videoOffset }),
    enabled: Boolean(id),
  });

  useEffect(() => {
    setDraft(null);
    setIsDirty(false);
    setFieldErrors({});
    setSavedConfirmation(null);
    setDeleteTarget(null);
    setDeleteError(null);
    setSelectedToolJobId("");
  }, [id]);

  useEffect(() => {
    if (projectQuery.data && !isDirty) {
      setDraft(draftFromProject(projectQuery.data));
    }
  }, [projectQuery.data, isDirty]);

  const project = projectQuery.data;
  const assets = mediaQuery.data?.assets ?? [];
  const videos = videosQuery.data?.data ?? [];
  const videoMeta = videosQuery.data?.meta;

  useEffect(() => {
    if (!selectedToolJobId && videos.length > 0) {
      setSelectedToolJobId(videos[0].id);
    }
  }, [selectedToolJobId, videos]);

  const switchTab = (tab: ProjectTab) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("view");
        if (tab === "overview") next.delete("tab");
        else next.set("tab", tab);
        if (tab !== "videos") next.delete("offset");
        return next;
      },
      { replace: true }
    );
    if (tab === "overview" || tab === "references") {
      void mediaQuery.refetch();
      void projectQuery.refetch();
    }
    if (tab === "overview" || tab === "videos") {
      void videosQuery.refetch();
    }
  };

  const handleRenameProject = async (nextName: string) => {
    await renameProject(id, nextName);
    toast.success("Project renamed.");
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.project(id) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() }),
      queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() }),
    ]);
  };

  const renameVideoMutation = useMutation({
    mutationFn: ({ videoId, title }: { videoId: string; title: string }) =>
      renameVideo(videoId, title),
    onSuccess: () => {
      toast.success("Video title updated.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.project(id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
    },
  });

  const saveSettingsMutation = useMutation({
    mutationFn: async (currentDraft: SettingsDraft) => {
      if (!project) throw new Error("Project details have not finished loading.");
      const cleanBudget = currentDraft.budget_usd.trim();
      let budgetCents: number | null = null;
      if (cleanBudget !== "") {
        const dollars = Number(cleanBudget);
        const cents = Math.round(dollars * 100);
        budgetCents = cents > 0 ? cents : null;
      }
      const body = {
        schema_version: "1.0.0" as const,
        name: project.name,
        brief: currentDraft.brief,
        audience: currentDraft.audience.trim() || "General audience",
        language: currentDraft.language.trim(),
        style_id: currentDraft.style_id,
        output_formats: [currentDraft.output_format] as CreativeProject["output_formats"],
        budget_cents: budgetCents,
        voice_config: currentDraft.voice_config,
        speaker_cast:
          Object.keys(currentDraft.speaker_cast).length > 0 ? currentDraft.speaker_cast : null,
      };
      return request<ProjectSummary>(`/projects/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body,
      });
    },
    onSuccess: (updated) => {
      setIsDirty(false);
      setFieldErrors({});
      setDraft(draftFromProject(updated));
      const budgetText =
        updated.budget_cents != null ? formatCents(updated.budget_cents) : "No project cap";
      const msg = `Confirmed defaults saved: ${presentStyleLabel(updated.style_id)} · ${updated.language} · ${updated.audience} · Budget limit ${budgetText}.`;
      setSavedConfirmation(msg);
      toast.success("Project settings saved.");
      queryClient.setQueryData(queryKeys.project(id), updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
    },
  });

  const deleteRefMutation = useMutation({
    mutationFn: (assetId: string) => deleteProjectMedia(id, assetId),
    onSuccess: () => {
      toast.success("Reference removed from project.");
      setDeleteTarget(null);
      setDeleteError(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectMedia(id) });
      void queryClient.invalidateQueries({
        queryKey: ["studio", `/projects/${encodeURIComponent(id)}/media`],
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.project(id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
    },
    onError: (err) => {
      setDeleteTarget(null);
      setDeleteError(err);
    },
  });

  const handleSettingsSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!draft || !canProduce) return;
    setSavedConfirmation(null);

    const nextErrors: { language?: string; budget_usd?: string } = {};
    const lang = draft.language.trim();
    if (lang.length < 1 || lang.length > 30) {
      nextErrors.language = "Enter a valid default language code (1–30 characters).";
    }

    const rawBudget = draft.budget_usd.trim();
    if (rawBudget !== "") {
      const parsed = Number(rawBudget);
      const cents = Math.round(parsed * 100);
      if (!Number.isFinite(parsed) || parsed < 0 || cents > 1_000_000 || (parsed > 0 && cents < 1)) {
        nextErrors.budget_usd = "Enter a budget between $0.01 and $10,000.00, or leave blank for no limit.";
      }
    }

    setFieldErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;
    saveSettingsMutation.mutate(draft);
  };

  const updateDraft = (patch: Partial<SettingsDraft>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
    setIsDirty(true);
    setSavedConfirmation(null);
  };

  const pendingChangesSummary = useMemo(() => {
    if (!project || !draft || !isDirty) return [];
    const changes: string[] = [];
    const origBudget =
      project.budget_cents != null && project.budget_cents > 0
        ? formatCents(project.budget_cents)
        : "No project cap";
    const parsedBudget = draft.budget_usd.trim() ? Number(draft.budget_usd.trim()) : 0;
    const nextBudgetCents = Number.isFinite(parsedBudget) && parsedBudget > 0 ? Math.round(parsedBudget * 100) : null;
    if ((project.budget_cents ?? null) !== nextBudgetCents) {
      changes.push(
        `Budget limit: ${origBudget} -> ${nextBudgetCents != null ? formatCents(nextBudgetCents) : "No project cap"}`
      );
    }
    if (project.style_id !== draft.style_id) {
      changes.push(
        `Default style: ${presentStyleLabel(project.style_id)} -> ${presentStyleLabel(draft.style_id)}`
      );
    }
    if (project.language !== draft.language.trim()) {
      changes.push(`Language: ${project.language} -> ${draft.language.trim() || "—"}`);
    }
    if (project.audience !== (draft.audience.trim() || "General audience")) {
      changes.push(`Audience updated`);
    }
    if ((project.output_formats?.[0] ?? "9:16") !== draft.output_format) {
      changes.push(`Output format: ${draft.output_format}`);
    }
    if (project.brief !== draft.brief) {
      changes.push("Creative brief updated");
    }
    if (
      JSON.stringify(project.voice_config ?? null) !== JSON.stringify(draft.voice_config) ||
      JSON.stringify(project.speaker_cast ?? {}) !== JSON.stringify(draft.speaker_cast)
    ) {
      changes.push("Project audio defaults updated");
    }
    return changes;
  }, [project, draft, isDirty]);

  if (projectQuery.isLoading) {
    return <LoadingState variant="detail" label="Loading project workspace" />;
  }

  if (projectQuery.isError || !project) {
    return (
      <div className="space-y-4">
        <Link
          to="/projects"
          className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-primary)] hover:underline"
        >
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          <span>Back to projects</span>
        </Link>
        <ErrorState
          error={projectQuery.error}
          onRetry={() => void projectQuery.refetch()}
          retrying={projectQuery.isFetching}
        />
      </div>
    );
  }

  const hasDemoArtifact = videos.some((v) => v.stage2_model === "demo-fixture");
  const hasAnyVideo = videos.length > 0 || project.video_count > 0;
  const createInProjectUrl = `/create?project_id=${encodeURIComponent(id)}`;
  const videoRangeStart = videos.length > 0 ? videoOffset + 1 : 0;
  const videoRangeEnd = videoOffset + videos.length;
  const videoTotal = videoMeta?.total ?? null;
  const videoHasMore = Boolean(videoMeta?.has_more);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Project workspace"
        title={
          <InlineRename
            value={project.name}
            canEdit={canProduce}
            label="Rename project"
            onSave={handleRenameProject}
          />
        }
        subtitle={
          project.brief ||
          "Keep shared creative defaults, visual references, and project videos organized in one workspace."
        }
        meta={
          <>
            <span className="tabular-nums">
              {project.video_count} {project.video_count === 1 ? "video" : "videos"}
            </span>
            <span>·</span>
            <span className="tabular-nums">
              {project.reference_count}{" "}
              {project.reference_count === 1 ? "reference" : "references"}
            </span>
            <span>·</span>
            <span>
              Budget:{" "}
              {project.budget_cents != null ? formatCents(project.budget_cents) : "No project cap"}
            </span>
            <span>·</span>
            <span>
              Updated{" "}
              {formatRelativeTime(
                project.last_activity_at || project.updated_at || project.created_at
              )}
            </span>
          </>
        }
        actions={
          <>
            {canAdmin ? (
              <Link to={`/usage?project_id=${encodeURIComponent(id)}`}>
                <Button variant="outline" size="md">
                  <Coins className="h-4 w-4" aria-hidden="true" />
                  <span>View project usage</span>
                </Button>
              </Link>
            ) : null}
            {canProduce ? (
              <Link to={createInProjectUrl}>
                <Button variant="primary" size="md">
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Create video</span>
                </Button>
              </Link>
            ) : null}
          </>
        }
      />

      {hasDemoArtifact ? (
        <Surface
          padded="sm"
          className="border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[13px] font-medium text-[var(--color-warning-ink)]"
        >
          Demo / seeded local artifact detected in this project.
        </Surface>
      ) : null}

      <Tabs
        value={activeTab}
        onValueChange={(value) => switchTab(value as ProjectTab)}
      >
        <TabsList aria-label="Project sections">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="videos">
            <span>Videos</span>
            <Badge intent="neutral" className="ml-0.5 tabular-nums">
              {project.video_count}
            </Badge>
          </TabsTrigger>
          <TabsTrigger value="references">
            <span>References</span>
            <Badge intent="neutral" className="ml-0.5 tabular-nums">
              {assets.length || project.reference_count}
            </Badge>
          </TabsTrigger>
          <TabsTrigger value="settings">Project settings</TabsTrigger>
        </TabsList>

        {/* OVERVIEW TAB */}
        <TabsContent value="overview" className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Main overview column */}
            <div className="space-y-6 lg:col-span-8">
              <Surface padded="md" className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-[16px] font-semibold text-[var(--color-text)]">
                    Creative brief &amp; defaults
                  </h2>
                  {canProduce ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => switchTab("settings")}
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Edit defaults</span>
                    </Button>
                  ) : null}
                </div>

                {project.brief ? (
                  <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-[var(--color-text)]">
                    {project.brief}
                  </p>
                ) : (
                  <p className="text-[14px] text-[var(--color-text-muted)]">
                    No creative brief written yet. Add project-wide tone, visual rules, or audience guidance in Project settings.
                  </p>
                )}

                <dl className="grid grid-cols-1 gap-3 border-t border-[var(--color-border)] pt-4 sm:grid-cols-2 lg:grid-cols-3">
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Default language</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)]">
                      {project.language}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Visual style</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)]">
                      {presentStyleLabel(project.style_id)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Target audience</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)]">
                      {project.audience}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Budget limit</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)] tabular-nums">
                      {project.budget_cents != null
                        ? formatCents(project.budget_cents)
                        : "No project cap"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Output format</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)]">
                      {(project.output_formats ?? []).join(", ") || "Default framing"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[12px] text-[var(--color-text-muted)]">Created</dt>
                    <dd className="mt-0.5 text-[14px] font-medium text-[var(--color-text)]">
                      {formatDate(project.created_at)}
                    </dd>
                  </div>
                </dl>

                {project.voice_config ? (
                  <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2 text-[13px] text-[var(--color-text)]">
                    <span className="font-medium">Default narrator:</span>{" "}
                    {project.voice_config.voice_id} ({project.voice_config.provider_id}
                    {project.voice_config.model_id ? ` · ${project.voice_config.model_id}` : ""})
                  </div>
                ) : null}
              </Surface>

              {/* Recent videos in project */}
              <section aria-label="Recent project videos">
                <SectionHeader
                  title="Recent videos in this project"
                  description="Videos inherit this project's brief, language, style, and voice defaults."
                  action={
                    <div className="flex flex-wrap items-center gap-2">
                      {videos.length > 0 ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => switchTab("videos")}
                        >
                          View all videos
                        </Button>
                      ) : null}
                      {canProduce ? (
                        <Link to={createInProjectUrl}>
                          <Button variant="outline" size="sm">
                            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Create video in project</span>
                          </Button>
                        </Link>
                      ) : null}
                    </div>
                  }
                />

                {videosQuery.isLoading ? (
                  <LoadingState variant="cards" count={2} label="Loading project videos" />
                ) : videosQuery.isError ? (
                  <ErrorState
                    error={videosQuery.error}
                    onRetry={() => void videosQuery.refetch()}
                    retrying={videosQuery.isFetching}
                  />
                ) : videos.length > 0 ? (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {videos.slice(0, 6).map((video) => (
                      <VideoCard
                        key={video.id}
                        video={video}
                        canRename={canProduce}
                        onRename={async (videoId, nextTitle) => {
                          await renameVideoMutation.mutateAsync({ videoId, title: nextTitle });
                        }}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyState
                    compact
                    icon={<Film className="h-5 w-5" aria-hidden="true" />}
                    title="No videos in this project yet"
                    description="Create a video pre-filled with this project's defaults and reference assets."
                    action={
                      canProduce ? (
                        <Link to={createInProjectUrl}>
                          <Button variant="primary" size="sm">
                            <Plus className="h-4 w-4" aria-hidden="true" />
                            <span>Create video in project</span>
                          </Button>
                        </Link>
                      ) : undefined
                    }
                  />
                )}
              </section>
            </div>

            {/* Reference thumbnails summary sidebar */}
            <aside className="space-y-4 lg:col-span-4" aria-label="Reference thumbnails summary">
              <Surface padded="md" className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Images className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <h2 className="text-[15px] font-semibold text-[var(--color-text)]">
                      Reference media
                    </h2>
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => switchTab("references")}
                  >
                    Manage
                  </Button>
                </div>

                {mediaQuery.isLoading ? (
                  <LoadingState variant="rows" count={2} label="Loading references" />
                ) : mediaQuery.isError ? (
                  <ErrorState
                    error={mediaQuery.error}
                    onRetry={() => void mediaQuery.refetch()}
                  />
                ) : assets.length > 0 ? (
                  <>
                    <div className="grid grid-cols-2 gap-2.5">
                      {assets.slice(0, 6).map((asset) => (
                        <ReferenceThumbTile key={asset.id} asset={asset} />
                      ))}
                    </div>
                    {assets.length > 6 ? (
                      <p className="text-[12px] text-[var(--color-text-muted)]">
                        +{assets.length - 6} more reference{assets.length - 6 === 1 ? "" : "s"} in the References tab
                      </p>
                    ) : null}
                  </>
                ) : (
                  <div className="space-y-3 rounded-[8px] border border-dashed border-[var(--color-border)] p-4">
                    <p className="text-[13px] text-[var(--color-text-muted)]">
                      No reference images, clips, or audio attached yet.
                    </p>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => switchTab("references")}
                    >
                      Open References
                    </Button>
                  </div>
                )}
              </Surface>
            </aside>
          </div>
        </TabsContent>

        {/* VIDEOS TAB */}
        <TabsContent value="videos" className="space-y-6">
          <SectionHeader
            title="Project videos"
            description="All video productions created inside this project."
            action={
              canProduce ? (
                <Link to={createInProjectUrl}>
                  <Button variant="primary" size="sm">
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    <span>Create video in project</span>
                  </Button>
                </Link>
              ) : undefined
            }
          />

          {videosQuery.isLoading ? (
            <LoadingState variant="cards" count={6} label="Loading project videos" />
          ) : videosQuery.isError ? (
            <ErrorState
              error={videosQuery.error}
              onRetry={() => void videosQuery.refetch()}
              retrying={videosQuery.isFetching}
            />
          ) : videos.length === 0 ? (
            <EmptyState
              icon={<Film className="h-5 w-5" aria-hidden="true" />}
              title="No videos in this project yet"
              description="Launch a new video production with this project's style, brief, and references."
              action={
                canProduce ? (
                  <Link to={createInProjectUrl}>
                    <Button variant="primary" size="md">
                      <Plus className="h-4 w-4" aria-hidden="true" />
                      <span>Create video in project</span>
                    </Button>
                  </Link>
                ) : undefined
              }
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
              {videos.map((video) => (
                <VideoCard
                  key={video.id}
                  video={video}
                  canRename={canProduce}
                  onRename={async (videoId, nextTitle) => {
                    await renameVideoMutation.mutateAsync({ videoId, title: nextTitle });
                  }}
                />
              ))}
            </div>
          )}

          {videos.length > 0 || videoOffset > 0 ? (
            <div className="flex flex-col gap-3 border-t border-[var(--color-border)] pt-4 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-[13px] text-[var(--color-text-muted)] tabular-nums">
                {videos.length > 0 ? (
                  videoTotal !== null ? (
                    <>
                      Showing <span className="font-medium text-[var(--color-text)]">{videoRangeStart} to {videoRangeEnd}</span>{" "}
                      of <span className="font-medium text-[var(--color-text)]">{videoTotal}</span> videos
                    </>
                  ) : (
                    <>
                      Showing <span className="font-medium text-[var(--color-text)]">{videoRangeStart} to {videoRangeEnd}</span>
                    </>
                  )
                ) : (
                  "No videos on this page"
                )}
              </p>

              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={videoOffset <= 0 || videosQuery.isFetching}
                  onClick={() =>
                    setSearchParams(
                      (prev) => {
                        const next = new URLSearchParams(prev);
                        next.set("tab", "videos");
                        const prevOff = Math.max(0, videoOffset - PAGE_SIZE);
                        if (prevOff === 0) next.delete("offset");
                        else next.set("offset", String(prevOff));
                        return next;
                      },
                      { replace: true }
                    )
                  }
                >
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  <span>Previous</span>
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!videoHasMore || videosQuery.isFetching}
                  onClick={() =>
                    setSearchParams(
                      (prev) => {
                        const next = new URLSearchParams(prev);
                        next.set("tab", "videos");
                        next.set("offset", String(videoOffset + PAGE_SIZE));
                        return next;
                      },
                      { replace: true }
                    )
                  }
                >
                  <span>Next</span>
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </div>
          ) : null}
        </TabsContent>

        {/* REFERENCES TAB */}
        <TabsContent value="references" className="space-y-6">
          <Surface
            padded="md"
            className="border-[var(--color-border-info)] bg-[var(--color-info-soft)]"
          >
            <div className="flex items-start gap-3">
              <ShieldCheck
                className="mt-0.5 h-5 w-5 shrink-0 text-[var(--color-info-ink)]"
                aria-hidden="true"
              />
              <div className="space-y-1">
                <h2 className="text-[14px] font-semibold text-[var(--color-info-ink)]">
                  Provenance &amp; safe reference deletion
                </h2>
                <p className="text-[13px] leading-relaxed text-[var(--color-text)]">
                  References that have already been attached to a queued or completed video production are locked for provenance and cannot be deleted. Unused project references can be safely removed below.
                </p>
              </div>
            </div>
          </Surface>

          <ProjectReferences id={id} canProduce={canProduce} />

          {canProduce && assets.length > 0 ? (
            <Surface padded="md" className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                    Remove unattached references
                  </h3>
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Deleting a reference removes its stored file only if no video job references it.
                  </p>
                </div>
              </div>

              {deleteError ? <ErrorState error={deleteError} /> : null}

              <div className="divide-y divide-[var(--color-border)] rounded-[8px] border border-[var(--color-border)]">
                {assets.map((asset) => (
                  <div
                    key={asset.id}
                    className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[14px] font-medium text-[var(--color-text)]">
                        {asset.label}
                      </p>
                      <p className="text-[12px] text-[var(--color-text-muted)]">
                        {asset.role.replace(/_/g, " ")} ·{" "}
                        {asset.rights === "authorized_reuse" ? "Reuse authorized" : "Inspiration only"}
                      </p>
                    </div>
                    <Button
                      variant="dangerOutline"
                      size="sm"
                      disabled={deleteRefMutation.isPending}
                      onClick={() => {
                        setDeleteError(null);
                        setDeleteTarget(asset);
                      }}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Delete reference</span>
                    </Button>
                  </div>
                ))}
              </div>
            </Surface>
          ) : null}
        </TabsContent>

        {/* PROJECT SETTINGS TAB */}
        <TabsContent value="settings" className="space-y-6">
          <Surface padded="lg" className="space-y-5">
            <div className="flex flex-col gap-1 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-[17px] font-semibold text-[var(--color-text)]">
                  Project defaults &amp; budget
                </h2>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Changes here apply to newly created videos in this project without modifying past versions.
                </p>
              </div>
              {isDirty ? <Badge intent="attention">Unsaved changes</Badge> : null}
            </div>

            {!canProduce ? (
              <Surface
                muted
                padded="sm"
                className="text-[13px] text-[var(--color-text-muted)]"
              >
                You have read-only access to project settings. Contact a workspace creator or admin to make edits.
              </Surface>
            ) : null}

            {draft ? (
              <form onSubmit={handleSettingsSubmit} noValidate className="space-y-5">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <FormField label="Audience">
                    {({ id: fieldId }) => (
                      <Input
                        id={fieldId}
                        disabled={!canProduce || saveSettingsMutation.isPending}
                        maxLength={240}
                        value={draft.audience}
                        onChange={(e) => updateDraft({ audience: e.target.value })}
                      />
                    )}
                  </FormField>

                  <FormField
                    label="Default language"
                    error={fieldErrors.language}
                  >
                    {({ id: fieldId, describedBy, hasError }) => (
                      <Input
                        id={fieldId}
                        aria-describedby={describedBy}
                        hasError={hasError}
                        disabled={!canProduce || saveSettingsMutation.isPending}
                        maxLength={30}
                        value={draft.language}
                        onChange={(e) => updateDraft({ language: e.target.value })}
                      />
                    )}
                  </FormField>

                  <FormField label="Default visual style">
                    {({ id: fieldId }) => (
                      <SelectNative
                        id={fieldId}
                        disabled={!canProduce || saveSettingsMutation.isPending}
                        value={draft.style_id}
                        onChange={(e) => updateDraft({ style_id: e.target.value })}
                      >
                        {Object.entries(STYLE_LABELS).map(([key, info]) => (
                          <option key={key} value={key}>
                            {info.label}
                          </option>
                        ))}
                      </SelectNative>
                    )}
                  </FormField>

                  <FormField label="Default output format">
                    {({ id: fieldId }) => (
                      <SelectNative
                        id={fieldId}
                        disabled={!canProduce || saveSettingsMutation.isPending}
                        value={draft.output_format}
                        onChange={(e) =>
                          updateDraft({ output_format: e.target.value as OutputFormat })
                        }
                      >
                        {OUTPUT_FORMAT_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </SelectNative>
                    )}
                  </FormField>

                  <FormField
                    label="Project budget (USD)"
                    optional
                    helper="Maximum total budget reserved across videos in this project. Leave blank for no project cap."
                    error={fieldErrors.budget_usd}
                  >
                    {({ id: fieldId, describedBy, hasError }) => (
                      <Input
                        id={fieldId}
                        type="number"
                        min={0}
                        max={10000}
                        step="0.01"
                        aria-describedby={describedBy}
                        hasError={hasError}
                        disabled={!canProduce || saveSettingsMutation.isPending}
                        placeholder="No cap"
                        value={draft.budget_usd}
                        onChange={(e) => updateDraft({ budget_usd: e.target.value })}
                      />
                    )}
                  </FormField>
                </div>

                <FormField label="Creative brief">
                  {({ id: fieldId }) => (
                    <Textarea
                      id={fieldId}
                      rows={4}
                      maxLength={5000}
                      disabled={!canProduce || saveSettingsMutation.isPending}
                      value={draft.brief}
                      onChange={(e) => updateDraft({ brief: e.target.value })}
                    />
                  )}
                </FormField>

                {canProduce ? (
                  <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                    <VoiceBrowserPanel
                      value={draft.voice_config}
                      speakerCast={draft.speaker_cast}
                      language={draft.language || "en"}
                      onChange={(nextVoice) => updateDraft({ voice_config: nextVoice })}
                      onSpeakerCastChange={(nextCast) => updateDraft({ speaker_cast: nextCast })}
                      isAdmin={canAdmin}
                    />
                  </div>
                ) : null}

                {pendingChangesSummary.length > 0 ? (
                  <Surface
                    padded="sm"
                    className="border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
                  >
                    <div className="flex items-start gap-2.5">
                      <AlertCircle
                        className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning-ink)]"
                        aria-hidden="true"
                      />
                      <div className="space-y-1 text-[13px]">
                        <p className="font-semibold text-[var(--color-warning-ink)]">
                          Pending updates to project budget &amp; defaults
                        </p>
                        <ul className="list-disc pl-4 text-[var(--color-text)]">
                          {pendingChangesSummary.map((item) => (
                            <li key={item}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </Surface>
                ) : null}

                {saveSettingsMutation.isError ? (
                  <ErrorState error={saveSettingsMutation.error} />
                ) : null}

                {savedConfirmation ? (
                  <div
                    role="status"
                    className="flex items-start gap-2.5 rounded-[8px] border border-[var(--color-border-success)] bg-[var(--color-success-soft)] px-3.5 py-2.5 text-[13px] text-[var(--color-success-ink)]"
                  >
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{savedConfirmation}</span>
                  </div>
                ) : null}

                {canProduce ? (
                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] pt-4">
                    {isDirty ? (
                      <Button
                        variant="outline"
                        size="md"
                        disabled={saveSettingsMutation.isPending}
                        onClick={() => {
                          setDraft(draftFromProject(project));
                          setIsDirty(false);
                          setFieldErrors({});
                          saveSettingsMutation.reset();
                        }}
                      >
                        Discard changes
                      </Button>
                    ) : null}
                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      pending={saveSettingsMutation.isPending}
                      pendingText="Saving settings..."
                    >
                      Save project settings
                    </Button>
                  </div>
                ) : null}
              </form>
            ) : null}
          </Surface>

          {/* Clearly separated DirectVideoGeneratorPanel / HybridEditorPanel launch controls when a video exists */}
          {hasAnyVideo ? (
            <Surface padded="lg" className="space-y-4">
              <div className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 md:flex-row md:items-center md:justify-between">
                <div>
                  <h2 className="text-[16px] font-semibold text-[var(--color-text)]">
                    Advanced clip generation &amp; timeline editor
                  </h2>
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Launch direct AI clip generation or open a project video in the Hybrid Timeline Editor.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant={activeTool === "direct" ? "primary" : "outline"}
                    size="sm"
                    onClick={() =>
                      setActiveTool((cur) => (cur === "direct" ? "none" : "direct"))
                    }
                  >
                    <Film className="h-4 w-4" aria-hidden="true" />
                    <span>
                      {activeTool === "direct"
                        ? "Hide Direct AI Generator"
                        : "Launch Direct AI Generator"}
                    </span>
                  </Button>
                  <Button
                    variant={activeTool === "editor" ? "primary" : "outline"}
                    size="sm"
                    onClick={() =>
                      setActiveTool((cur) => (cur === "editor" ? "none" : "editor"))
                    }
                  >
                    <Wand2 className="h-4 w-4" aria-hidden="true" />
                    <span>
                      {activeTool === "editor"
                        ? "Hide Hybrid Timeline Editor"
                        : "Launch Hybrid Timeline Editor"}
                    </span>
                  </Button>
                </div>
              </div>

              {videos.length > 0 ? (
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <label
                    htmlFor="project-tool-video-select"
                    className="flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-text)]"
                  >
                    <Layers className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>Target project video:</span>
                  </label>
                  <SelectNative
                    id="project-tool-video-select"
                    value={selectedToolJobId}
                    onChange={(e) => setSelectedToolJobId(e.target.value)}
                    className="min-h-[38px] sm:max-w-md"
                  >
                    {videos.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.display_title}
                      </option>
                    ))}
                  </SelectNative>
                </div>
              ) : null}

              {activeTool === "direct" ? (
                <DirectVideoGeneratorPanel
                  projectId={id}
                  jobId={selectedToolJobId || undefined}
                  canProduce={canProduce}
                />
              ) : null}

              {activeTool === "editor" ? (
                <HybridEditorPanel
                  projectId={id}
                  jobId={selectedToolJobId || undefined}
                  canProduce={canProduce}
                />
              ) : null}
            </Surface>
          ) : (
            <Surface padded="md" muted className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-[13px] text-[var(--color-text-muted)]">
                Direct clips and the Hybrid Timeline Editor appear after the first video is created.
              </div>
              {canProduce ? (
                <Link to={createInProjectUrl}>
                  <Button variant="outline" size="sm" className="bg-white">
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Create first video</span>
                  </Button>
                </Link>
              ) : null}
            </Surface>
          )}
        </TabsContent>
      </Tabs>

      <ConfirmAction
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open && !deleteRefMutation.isPending) setDeleteTarget(null);
        }}
        title="Delete project reference"
        description={`Remove "${deleteTarget?.label ?? "this reference"}" from ${project.name}?`}
        consequence="If this reference is already attached to any video production, deletion will be blocked to preserve provenance."
        confirmLabel="Delete reference"
        destructive
        pending={deleteRefMutation.isPending}
        onConfirm={async () => {
          if (!deleteTarget) return;
          await deleteRefMutation.mutateAsync(deleteTarget.id);
        }}
      />
    </div>
  );
}
