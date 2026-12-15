import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  Film,
  FolderKanban,
  Images,
  MoreHorizontal,
  Pencil,
  Plus,
  Search,
} from "lucide-react";
import { toast } from "sonner";
import type { z } from "zod";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../design-system/components/DropdownMenu";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import {
  createIdempotencyKey,
  listProjectsPage,
  renameProject,
  request,
  safeMedia,
  type ProjectSummary,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { presentStyleLabel, STYLE_LABELS } from "../../lib/status-presentation";
import { formatCents, formatDateTime, formatRelativeTime } from "../../lib/time";
import { createProjectSchema, inlineRenameSchema } from "../../lib/validation";

const PAGE_SIZE = 24;

type SortOption = "updated_desc" | "created_desc" | "name_asc" | "name_desc";
type CreateProjectInput = z.input<typeof createProjectSchema>;
type CreateProjectOutput = z.output<typeof createProjectSchema>;

function normalizeSort(raw: string | null): SortOption {
  if (
    raw === "created_desc" ||
    raw === "name_asc" ||
    raw === "name_desc" ||
    raw === "updated_desc"
  ) {
    return raw;
  }
  return "updated_desc";
}

function ProjectCardThumbnail({
  src,
  alt,
  styleLabel,
}: {
  src?: string | null;
  alt: string;
  styleLabel: string;
}) {
  const [errored, setErrored] = useState(false);
  const safeSrc = !errored ? safeMedia(src ?? undefined) : undefined;

  return (
    <div className="relative aspect-video w-full overflow-hidden border-b border-[var(--color-border)] bg-[var(--color-surface-muted)]">
      {safeSrc ? (
        <img
          src={safeSrc}
          alt={alt}
          loading="lazy"
          onError={() => setErrored(true)}
          className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.01]"
        />
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-[#eef2ef] px-4 text-center text-[var(--color-text-muted)]">
          <FolderKanban className="h-6 w-6 text-[var(--color-primary)]/70" aria-hidden="true" />
          <span className="text-[12px] font-medium">No preview media yet</span>
        </div>
      )}
      <div className="pointer-events-none absolute bottom-2 left-2">
        <span className="rounded-[4px] bg-[#1b2926]/80 px-1.5 py-0.5 text-[11px] font-medium text-white">
          {styleLabel}
        </span>
      </div>
    </div>
  );
}

export function ProjectsPage() {
  const { identity } = useSession();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const canProduce = hasCapability(identity, "produce");

  const urlQ = (searchParams.get("q") ?? "").trim();
  const sort = normalizeSort(searchParams.get("sort"));
  const parsedOffset = Number.parseInt(searchParams.get("offset") ?? "0", 10);
  const offset = Number.isFinite(parsedOffset) && parsedOffset > 0 ? parsedOffset : 0;

  const [searchInput, setSearchInput] = useState(searchParams.get("q") ?? "");
  const [createOpen, setCreateOpen] = useState(false);
  const [budgetUsdInput, setBudgetUsdInput] = useState("25");
  const [createServerError, setCreateServerError] = useState<unknown>(null);

  const [renameTarget, setRenameTarget] = useState<ProjectSummary | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const intentKeysRef = useRef(new Map<string, string>());
  const getIdempotencyKey = (payload: unknown) => {
    const keyString = JSON.stringify(payload);
    let existing = intentKeysRef.current.get(keyString);
    if (!existing) {
      existing = createIdempotencyKey();
      intentKeysRef.current.set(keyString, existing);
    }
    return existing;
  };

  useEffect(() => {
    setSearchInput(searchParams.get("q") ?? "");
  }, [urlQ]);

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === urlQ) return;
    const timer = window.setTimeout(() => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (trimmed) next.set("q", trimmed);
          else next.delete("q");
          next.delete("offset");
          return next;
        },
        { replace: true }
      );
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput, urlQ, setSearchParams]);

  const queryParams = useMemo(
    () => ({
      q: urlQ || undefined,
      sort,
      limit: PAGE_SIZE,
      offset,
    }),
    [urlQ, sort, offset]
  );

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects(queryParams),
    queryFn: () => listProjectsPage(queryParams),
  });

  const form = useForm<CreateProjectInput, unknown, CreateProjectOutput>({
    resolver: zodResolver(createProjectSchema),
    defaultValues: {
      name: "",
      brief: "",
      audience: "General audience",
      language: "en",
      style_id: "motion_graphics",
      budget_cents: 2500,
    },
  });

  const openCreateDialog = () => {
    form.reset({
      name: "",
      brief: "",
      audience: "General audience",
      language: "en",
      style_id: "motion_graphics",
      budget_cents: 2500,
    });
    setBudgetUsdInput("25");
    setCreateServerError(null);
    setCreateOpen(true);
  };

  const createMutation = useMutation({
    mutationFn: async (values: CreateProjectOutput) => {
      const body = {
        schema_version: "1.0.0" as const,
        name: values.name.trim(),
        brief: values.brief.trim(),
        audience: values.audience.trim() || "General audience",
        language: values.language.trim() || "en",
        style_id: values.style_id,
        output_formats: ["9:16"] as const,
        budget_cents: values.budget_cents > 0 ? values.budget_cents : null,
      };
      return request<ProjectSummary>("/projects", {
        method: "POST",
        body,
        idempotencyKey: getIdempotencyKey(body),
      });
    },
    onSuccess: (created) => {
      toast.success("Project created.");
      setCreateOpen(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
      navigate(`/projects/${encodeURIComponent(created.id)}`);
    },
    onError: (err) => {
      setCreateServerError(err);
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => renameProject(id, name),
    onSuccess: (_updated, vars) => {
      toast.success("Project renamed.");
      setRenameTarget(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.project(vars.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
    },
  });

  const handleRenameSubmit = async () => {
    if (!renameTarget) return;
    const parsed = inlineRenameSchema.safeParse({ value: renameDraft });
    if (!parsed.success) {
      setRenameError(parsed.error.issues[0]?.message ?? "Enter a valid project name.");
      return;
    }
    setRenameError(null);
    try {
      await renameMutation.mutateAsync({ id: renameTarget.id, name: parsed.data.value });
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Could not rename project.");
    }
  };

  const updateParam = useCallback(
    (updates: Record<string, string | null>, resetOffset = false) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(updates)) {
            if (v === null || v === "") next.delete(k);
            else next.set(k, v);
          }
          if (resetOffset) next.delete("offset");
          return next;
        },
        { replace: true }
      );
    },
    [setSearchParams]
  );

  const projects = projectsQuery.data?.data ?? [];
  const meta = projectsQuery.data?.meta;
  const rangeStart = projects.length > 0 ? offset + 1 : 0;
  const rangeEnd = offset + projects.length;
  const totalCount = meta?.total ?? null;
  const hasMore = Boolean(meta?.has_more);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        subtitle="Group related videos with shared creative briefs, reference media, voice casting, and budget limits."
        actions={
          canProduce ? (
            <Button variant="primary" size="md" onClick={openCreateDialog}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>New project</span>
            </Button>
          ) : undefined
        }
      />

      {/* Search & sort toolbar */}
      <Surface padded="sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative min-w-[220px] flex-1 sm:max-w-sm">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search projects by name..."
              aria-label="Search projects"
              className="min-h-[38px] pl-9"
            />
          </div>

          <SelectNative
            aria-label="Sort projects"
            value={sort}
            onChange={(e) => updateParam({ sort: e.target.value }, true)}
            className="min-h-[38px] w-auto min-w-[180px]"
          >
            <option value="updated_desc">Recently active</option>
            <option value="created_desc">Newest created</option>
            <option value="name_asc">Name (A–Z)</option>
            <option value="name_desc">Name (Z–A)</option>
          </SelectNative>
        </div>
      </Surface>

      {/* Content */}
      {projectsQuery.isLoading ? (
        <LoadingState variant="cards" count={6} label="Loading projects" />
      ) : projectsQuery.isError ? (
        <ErrorState
          error={projectsQuery.error}
          onRetry={() => void projectsQuery.refetch()}
          retrying={projectsQuery.isFetching}
        />
      ) : projects.length === 0 ? (
        urlQ ? (
          <EmptyState
            icon={<Search className="h-5 w-5" aria-hidden="true" />}
            title="No projects match this search"
            description="Try a different search term or clear your search filter."
            action={
              <Button
                variant="outline"
                size="md"
                onClick={() => {
                  setSearchInput("");
                  updateParam({ q: null }, true);
                }}
              >
                Clear search
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<FolderKanban className="h-5 w-5" aria-hidden="true" />}
            title="No projects yet"
            description="Create a project to keep shared briefs, reference images, voice direction, and budgets together."
            action={
              canProduce ? (
                <Button variant="primary" size="md" onClick={openCreateDialog}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>New project</span>
                </Button>
              ) : undefined
            }
          />
        )
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {projects.map((project) => {
            const styleLabel = presentStyleLabel(project.style_id);
            const activityTs =
              project.last_activity_at || project.updated_at || project.created_at;
            const projectUrl = `/projects/${encodeURIComponent(project.id)}`;

            return (
              <Surface
                key={project.id}
                padded="none"
                className="group flex flex-col overflow-hidden transition-colors hover:border-[var(--color-border-strong)]"
              >
                <Link
                  to={projectUrl}
                  className="block focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-focus)]"
                >
                  <ProjectCardThumbnail
                    src={project.thumbnail_url}
                    alt={`Thumbnail for ${project.name}`}
                    styleLabel={styleLabel}
                  />
                </Link>

                <div className="flex flex-1 flex-col justify-between gap-3 p-4">
                  <div className="space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <Link
                        to={projectUrl}
                        className="min-w-0 flex-1 rounded-[4px] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                      >
                        <h2 className="line-clamp-1 text-[16px] font-semibold text-[var(--color-text)] group-hover:text-[var(--color-primary)]">
                          {project.name}
                        </h2>
                      </Link>

                      {canProduce ? (
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <button
                              type="button"
                              aria-label={`Actions for ${project.name}`}
                              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] cursor-pointer"
                            >
                              <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                            </button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem asChild>
                              <Link to={projectUrl}>
                                <FolderKanban className="h-4 w-4" aria-hidden="true" />
                                <span>Open project</span>
                              </Link>
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onSelect={() => {
                                setRenameTarget(project);
                                setRenameDraft(project.name);
                                setRenameError(null);
                              }}
                            >
                              <Pencil className="h-4 w-4" aria-hidden="true" />
                              <span>Rename project</span>
                            </DropdownMenuItem>
                            <DropdownMenuItem asChild>
                              <Link to={`/create?project_id=${encodeURIComponent(project.id)}`}>
                                <Plus className="h-4 w-4" aria-hidden="true" />
                                <span>Create video in project</span>
                              </Link>
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      ) : null}
                    </div>

                    <p className="line-clamp-2 min-h-[38px] text-[13px] leading-snug text-[var(--color-text-muted)]">
                      {project.brief || "No creative brief configured yet."}
                    </p>

                    {project.latest_video_status ? (
                      <div className="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-2.5 py-2">
                        <span className="truncate text-[12px] font-medium text-[var(--color-text)]">
                          {project.latest_video_title || "Latest video"}
                        </span>
                        <StatusBadge status={project.latest_video_status} short />
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-2 rounded-[8px] border border-dashed border-[var(--color-border)] px-2.5 py-2">
                        <span className="text-[12px] text-[var(--color-text-muted)]">
                          No videos produced yet
                        </span>
                        {project.budget_cents != null ? (
                          <Badge intent="neutral">Cap {formatCents(project.budget_cents)}</Badge>
                        ) : null}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-2.5 text-[12px] text-[var(--color-text-muted)] tabular-nums">
                    <div className="flex items-center gap-3">
                      <span className="inline-flex items-center gap-1">
                        <Film className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>
                          {project.video_count}{" "}
                          {project.video_count === 1 ? "video" : "videos"}
                        </span>
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Images className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>
                          {project.reference_count}{" "}
                          {project.reference_count === 1 ? "ref" : "refs"}
                        </span>
                      </span>
                    </div>
                    <span title={formatDateTime(activityTs)}>
                      Active {formatRelativeTime(activityTs)}
                    </span>
                  </div>
                </div>
              </Surface>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      {projects.length > 0 || offset > 0 ? (
        <div className="flex flex-col gap-3 border-t border-[var(--color-border)] pt-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[13px] text-[var(--color-text-muted)] tabular-nums">
            {projects.length > 0 ? (
              totalCount !== null ? (
                <>
                  Showing <span className="font-medium text-[var(--color-text)]">{rangeStart}–{rangeEnd}</span>{" "}
                  of <span className="font-medium text-[var(--color-text)]">{totalCount}</span> projects
                </>
              ) : (
                <>
                  Showing <span className="font-medium text-[var(--color-text)]">{rangeStart}–{rangeEnd}</span>
                </>
              )
            ) : (
              "No projects on this page"
            )}
          </p>

          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={offset <= 0 || projectsQuery.isFetching}
              onClick={() => updateParam({ offset: String(Math.max(0, offset - PAGE_SIZE)) })}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              <span>Previous</span>
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={!hasMore || projectsQuery.isFetching}
              onClick={() => updateParam({ offset: String(offset + PAGE_SIZE) })}
            >
              <span>Next</span>
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>
      ) : null}

      {/* New Project Radix Dialog (RHF + Zod createProjectSchema) */}
      <Dialog
        open={createOpen}
        onOpenChange={(open) => {
          if (!createMutation.isPending) setCreateOpen(open);
        }}
      >
        <DialogContent
          title="New project"
          description="Set default creative direction, visual style, and an optional spending limit for videos in this project."
        >
          <form
            onSubmit={form.handleSubmit((values) => createMutation.mutate(values))}
            noValidate
            className="space-y-4"
          >
            <FormField
              label="Project name"
              error={form.formState.errors.name?.message}
            >
              {({ id, describedBy, hasError }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  hasError={hasError}
                  maxLength={120}
                  placeholder="e.g. Science explainers"
                  {...form.register("name")}
                />
              )}
            </FormField>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <FormField
                label="Audience"
                optional
                error={form.formState.errors.audience?.message}
              >
                {({ id, describedBy, hasError }) => (
                  <Input
                    id={id}
                    aria-describedby={describedBy}
                    hasError={hasError}
                    maxLength={240}
                    placeholder="General audience"
                    {...form.register("audience")}
                  />
                )}
              </FormField>

              <FormField
                label="Default language"
                error={form.formState.errors.language?.message}
              >
                {({ id, describedBy, hasError }) => (
                  <Input
                    id={id}
                    aria-describedby={describedBy}
                    hasError={hasError}
                    maxLength={16}
                    placeholder="en"
                    {...form.register("language")}
                  />
                )}
              </FormField>

              <FormField
                label="Default style"
                error={form.formState.errors.style_id?.message}
              >
                {({ id, describedBy, hasError }) => (
                  <SelectNative
                    id={id}
                    aria-describedby={describedBy}
                    hasError={hasError}
                    {...form.register("style_id")}
                  >
                    {Object.entries(STYLE_LABELS).map(([key, info]) => (
                      <option key={key} value={key}>
                        {info.label}
                      </option>
                    ))}
                  </SelectNative>
                )}
              </FormField>

              <FormField
                label="Project budget (USD)"
                optional
                helper="Optional reservation ceiling across videos in this project."
                error={form.formState.errors.budget_cents?.message}
              >
                {({ id, describedBy, hasError }) => (
                  <Input
                    id={id}
                    type="number"
                    min={0}
                    max={10000}
                    step="0.01"
                    aria-describedby={describedBy}
                    hasError={hasError}
                    value={budgetUsdInput}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setBudgetUsdInput(raw);
                      if (raw.trim() === "") {
                        form.setValue("budget_cents", 0, { shouldValidate: true });
                      } else {
                        const parsedNum = Number(raw);
                        form.setValue(
                          "budget_cents",
                          Number.isFinite(parsedNum) ? Math.round(parsedNum * 100) : -1,
                          { shouldValidate: true }
                        );
                      }
                    }}
                  />
                )}
              </FormField>
            </div>

            <FormField
              label="Creative brief"
              optional
              error={form.formState.errors.brief?.message}
            >
              {({ id, describedBy, hasError }) => (
                <Textarea
                  id={id}
                  rows={4}
                  maxLength={4000}
                  aria-describedby={describedBy}
                  hasError={hasError}
                  placeholder="Describe tone, pacing, recurring visual rules, and framing preferences..."
                  {...form.register("brief")}
                />
              )}
            </FormField>

            {createServerError ? <ErrorState error={createServerError} /> : null}

            <DialogFooter>
              <Button
                variant="outline"
                onClick={() => setCreateOpen(false)}
                disabled={createMutation.isPending}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                pending={createMutation.isPending}
                pendingText="Creating..."
              >
                Create project
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Rename Project Dialog (uses PATCH /projects/{id}/name via renameProject) */}
      <Dialog
        open={Boolean(renameTarget)}
        onOpenChange={(open) => {
          if (!open && !renameMutation.isPending) setRenameTarget(null);
        }}
      >
        <DialogContent
          title="Rename project"
          description="Updates the project name across Studio without altering your creative brief or budget settings."
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleRenameSubmit();
            }}
            className="space-y-3"
          >
            <div>
              <label htmlFor="rename-project-input" className="mb-1.5 block text-[14px] font-medium">
                Project name
              </label>
              <Input
                id="rename-project-input"
                value={renameDraft}
                onChange={(e) => setRenameDraft(e.target.value)}
                maxLength={160}
                hasError={Boolean(renameError)}
                autoFocus
              />
              {renameError ? (
                <p role="alert" className="mt-1.5 text-[13px] text-[var(--color-danger-ink)]">
                  {renameError}
                </p>
              ) : null}
            </div>
            <DialogFooter>
              <Button
                variant="outline"
                onClick={() => setRenameTarget(null)}
                disabled={renameMutation.isPending}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                pending={renameMutation.isPending}
                pendingText="Saving..."
              >
                Save name
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
