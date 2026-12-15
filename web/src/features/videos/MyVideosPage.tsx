import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import {
  ChevronLeft,
  ChevronRight,
  Film,
  FolderKanban,
  LayoutGrid,
  List,
  MoreHorizontal,
  Pencil,
  Play,
  Plus,
  Search,
  X,
} from "lucide-react";
import { toast } from "sonner";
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
import { Input, SelectNative } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { SegmentedFilter } from "../../design-system/components/Tabs";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { VideoCard } from "../../design-system/patterns/VideoCard";
import {
  listVideosPage,
  renameVideo,
  safeMedia,
  type VideoSummary,
} from "../../lib/api-client";
import { cn } from "../../lib/cn";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { presentStyleLabel, presentVideoStatus } from "../../lib/status-presentation";
import { formatDateTime, formatElapsed, formatRelativeTime } from "../../lib/time";

const PAGE_SIZE = 24;

const STATUS_TABS = [
  { value: "", label: "All" },
  { value: "creating", label: "Creating" },
  { value: "needs_review", label: "Needs review" },
  { value: "ready", label: "Ready" },
  { value: "published", label: "Published" },
  { value: "needs_attention", label: "Needs attention" },
] as const;

type SortOption = "updated_desc" | "created_desc" | "title_asc";
type ViewMode = "grid" | "list";

function normalizeSort(raw: string | null): SortOption {
  if (raw === "created_desc" || raw === "title_asc" || raw === "updated_desc") {
    return raw;
  }
  return "updated_desc";
}

function videoDestination(video: VideoSummary): string {
  return video.status === "awaiting_plan_review" || video.status === "awaiting_review"
    ? `/videos/${encodeURIComponent(video.id)}#review`
    : `/videos/${encodeURIComponent(video.id)}`;
}

function ListThumbnail({ src, alt }: { src?: string | null; alt: string }) {
  const [errored, setErrored] = useState(false);
  const safeSrc = !errored ? safeMedia(src ?? undefined) : undefined;
  return (
    <div className="flex h-12 w-20 shrink-0 items-center justify-center overflow-hidden rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-muted)]">
      {safeSrc ? (
        <img
          src={safeSrc}
          alt={alt}
          loading="lazy"
          onError={() => setErrored(true)}
          className="h-full w-full object-cover"
        />
      ) : (
        <Film className="h-4 w-4 text-[var(--color-primary)]/70" aria-hidden="true" />
      )}
    </div>
  );
}

const columnHelper = createColumnHelper<VideoSummary>();

export function MyVideosPage() {
  const { identity } = useSession();
  const location = useLocation();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const canProduce = hasCapability(identity, "produce");

  const urlQ = (searchParams.get("q") ?? "").trim();
  const urlStatus = (searchParams.get("status") ?? "").trim();
  const urlStatusGroup = (searchParams.get("status_group") ?? "").trim();
  const sort = normalizeSort(searchParams.get("sort"));
  const view: ViewMode = searchParams.get("view") === "list" ? "list" : "grid";
  const parsedOffset = Number.parseInt(searchParams.get("offset") ?? "0", 10);
  const offset = Number.isFinite(parsedOffset) && parsedOffset > 0 ? parsedOffset : 0;

  const [searchInput, setSearchInput] = useState(searchParams.get("q") ?? "");
  const [renameTarget, setRenameTarget] = useState<VideoSummary | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);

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
      status: urlStatus || undefined,
      status_group: urlStatusGroup || undefined,
      sort,
      limit: PAGE_SIZE,
      offset,
    }),
    [urlQ, urlStatus, urlStatusGroup, sort, offset]
  );

  const videosQuery = useQuery({
    queryKey: queryKeys.videos(queryParams),
    queryFn: () => listVideosPage(queryParams),
    refetchInterval: (query) =>
      query.state.data?.data.some((v) => presentVideoStatus(v.status).isActive)
        ? 6_000
        : false,
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => renameVideo(id, title),
    onSuccess: () => {
      toast.success("Video title updated.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
    },
  });

  const handleCardRename = useCallback(
    async (id: string, nextTitle: string) => {
      await renameMutation.mutateAsync({ id, title: nextTitle });
    },
    [renameMutation]
  );

  const openListRename = useCallback((video: VideoSummary) => {
    setRenameTarget(video);
    setDraftTitle(video.display_title);
    setRenameError(null);
  }, []);

  const submitListRename = async () => {
    if (!renameTarget) return;
    const clean = draftTitle.trim();
    if (!clean) {
      setRenameError("Enter a title for this video.");
      return;
    }
    setRenameError(null);
    try {
      await renameMutation.mutateAsync({ id: renameTarget.id, title: clean });
      setRenameTarget(null);
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Could not rename video.");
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

  const clearFilters = useCallback(() => {
    setSearchInput("");
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("q");
        next.delete("status");
        next.delete("status_group");
        next.delete("offset");
        return next;
      },
      { replace: true }
    );
  }, [setSearchParams]);

  const videos = videosQuery.data?.data ?? [];
  const meta = videosQuery.data?.meta;
  const hasActiveFilter = Boolean(urlQ || urlStatus || urlStatusGroup);

  const columns = useMemo(
    () => [
      columnHelper.accessor("display_title", {
        header: "Video",
        cell: ({ row }) => {
          const video = row.original;
          const dest = videoDestination(video);
          const styleId = (video.config as { style_id?: string } | undefined)?.style_id;
          const styleLabel = presentStyleLabel(styleId);
          return (
            <div className="flex min-w-[240px] items-center gap-3">
              <Link to={dest} className="shrink-0">
                <ListThumbnail src={video.thumbnail_url} alt={`Preview for ${video.display_title}`} />
              </Link>
              <div className="min-w-0">
                <Link
                  to={dest}
                  title={video.display_title}
                  className="line-clamp-1 font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)]"
                >
                  {video.display_title}
                </Link>
                <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[12px] text-[var(--color-text-muted)]">
                  <span>{styleLabel}</span>
                  {video.aspect_ratio ? <span>· {video.aspect_ratio}</span> : null}
                  {video.duration_seconds != null && video.duration_seconds > 0 ? (
                    <span className="tabular-nums">· {formatElapsed(video.duration_seconds)}</span>
                  ) : null}
                </div>
              </div>
            </div>
          );
        },
      }),
      columnHelper.accessor("status", {
        header: "Status",
        cell: ({ row }) => <StatusBadge status={row.original.status} short />,
      }),
      columnHelper.accessor("project_name", {
        header: "Project",
        cell: ({ row }) => {
          const video = row.original;
          if (!video.project_id) {
            return <span className="text-[13px] text-[var(--color-text-muted)]">Standalone</span>;
          }
          return (
            <Link
              to={`/projects/${encodeURIComponent(video.project_id)}`}
              className="inline-flex max-w-[180px] items-center gap-1.5 truncate text-[13px] font-medium text-[var(--color-text)] hover:text-[var(--color-primary)]"
            >
              <FolderKanban className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
              <span className="truncate">{video.project_name || "Project"}</span>
            </Link>
          );
        },
      }),
      columnHelper.accessor("updated_at", {
        header: "Updated",
        cell: ({ row }) => {
          const ts = row.original.updated_at || row.original.created_at;
          return (
            <span
              title={formatDateTime(ts)}
              className="whitespace-nowrap text-[13px] text-[var(--color-text-muted)] tabular-nums"
            >
              {formatRelativeTime(ts)}
            </span>
          );
        },
      }),
      columnHelper.display({
        id: "actions",
        header: () => <span className="sr-only">Actions</span>,
        cell: ({ row }) => {
          const video = row.original;
          const dest = videoDestination(video);
          const isReview =
            video.status === "awaiting_plan_review" || video.status === "awaiting_review";
          return (
            <div className="flex items-center justify-end gap-1.5">
              <Link to={dest}>
                <Button variant={isReview ? "primary" : "outline"} size="sm">
                  {isReview ? "Review" : "Open"}
                </Button>
              </Link>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button
                    type="button"
                    aria-label={`More actions for ${video.display_title}`}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-[8px] border border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] cursor-pointer"
                  >
                    <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem asChild>
                    <Link to={dest}>
                      <Play className="h-4 w-4" aria-hidden="true" />
                      <span>{presentVideoStatus(video.status).nextActionLabel}</span>
                    </Link>
                  </DropdownMenuItem>
                  {canProduce ? (
                    <DropdownMenuItem onSelect={() => openListRename(video)}>
                      <Pencil className="h-4 w-4" aria-hidden="true" />
                      <span>Rename video</span>
                    </DropdownMenuItem>
                  ) : null}
                  {video.project_id ? (
                    <DropdownMenuItem asChild>
                      <Link to={`/projects/${encodeURIComponent(video.project_id)}`}>
                        <FolderKanban className="h-4 w-4" aria-hidden="true" />
                        <span>Open project</span>
                      </Link>
                    </DropdownMenuItem>
                  ) : null}
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          );
        },
      }),
    ],
    [canProduce, openListRename]
  );

  const table = useReactTable({
    data: videos,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  const isJobsAlias = location.pathname.startsWith("/jobs");
  const activeTabValue = urlStatus ? "__specific__" : urlStatusGroup || "all";

  const rangeStart = videos.length > 0 ? offset + 1 : 0;
  const rangeEnd = offset + videos.length;
  const totalCount = meta?.total ?? null;
  const hasMore = Boolean(meta?.has_more);

  return (
    <div className="space-y-6">
      <PageHeader
        title={isJobsAlias ? "Activity & videos" : "My videos"}
        subtitle={
          isJobsAlias
            ? "Follow queued, active, and completed video productions across your workspace."
            : "Search, filter, and manage every video production and versioned export."
        }
        actions={
          canProduce ? (
            <Link to="/create">
              <Button variant="primary" size="md">
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Create video</span>
              </Button>
            </Link>
          ) : undefined
        }
      />

      {/* Filter & view toolbar */}
      <Surface padded="sm" className="space-y-3">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
          <SegmentedFilter
            ariaLabel="Filter videos by stage"
            value={activeTabValue}
            options={STATUS_TABS.map((t) => ({ value: t.value || "all", label: t.label }))}
            onChange={(nextVal) => {
              if (nextVal === "__specific__") return;
              updateParam(
                {
                  status: null,
                  status_group: nextVal === "all" ? null : nextVal,
                },
                true
              );
            }}
          />

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative min-w-[220px] flex-1 sm:w-64 sm:flex-initial">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
                aria-hidden="true"
              />
              <Input
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search title, topic, or project..."
                aria-label="Search videos"
                className="min-h-[38px] pl-9"
              />
            </div>

            <SelectNative
              aria-label="Sort videos"
              value={sort}
              onChange={(e) => updateParam({ sort: e.target.value }, true)}
              className="min-h-[38px] w-auto min-w-[170px]"
            >
              <option value="updated_desc">Recently updated</option>
              <option value="created_desc">Newest created</option>
              <option value="title_asc">Title (A–Z)</option>
            </SelectNative>

            <div
              role="group"
              aria-label="View layout"
              className="inline-flex items-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-0.5"
            >
              <button
                type="button"
                aria-label="Grid view"
                aria-pressed={view === "grid"}
                onClick={() => updateParam({ view: "grid" })}
                className={cn(
                  "inline-flex h-8 items-center gap-1.5 rounded-[6px] px-2.5 text-[13px] font-medium transition-colors cursor-pointer",
                  view === "grid"
                    ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
                    : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                )}
              >
                <LayoutGrid className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">Grid</span>
              </button>
              <button
                type="button"
                aria-label="List view"
                aria-pressed={view === "list"}
                onClick={() => updateParam({ view: "list" })}
                className={cn(
                  "inline-flex h-8 items-center gap-1.5 rounded-[6px] px-2.5 text-[13px] font-medium transition-colors cursor-pointer",
                  view === "list"
                    ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
                    : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                )}
              >
                <List className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">List</span>
              </button>
            </div>
          </div>
        </div>

        {urlStatus ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-2.5 text-[13px]">
            <span className="text-[var(--color-text-muted)]">Filtered by status:</span>
            <Badge intent="brand">{presentVideoStatus(urlStatus).shortLabel}</Badge>
            <button
              type="button"
              onClick={() => updateParam({ status: null }, true)}
              className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[12px] font-medium text-[var(--color-primary)] hover:bg-[var(--color-primary-soft)] cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Clear status filter</span>
            </button>
          </div>
        ) : null}
      </Surface>

      {/* Content */}
      {videosQuery.isLoading ? (
        <LoadingState variant={view === "list" ? "rows" : "cards"} count={6} label="Loading videos" />
      ) : videosQuery.isError ? (
        <ErrorState
          error={videosQuery.error}
          onRetry={() => void videosQuery.refetch()}
          retrying={videosQuery.isFetching}
        />
      ) : videos.length === 0 ? (
        hasActiveFilter ? (
          <EmptyState
            icon={<Search className="h-5 w-5" aria-hidden="true" />}
            title="No videos match this filter"
            description="Try adjusting your search query or switching to a different status tab."
            action={
              <Button variant="outline" size="md" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<Film className="h-5 w-5" aria-hidden="true" />}
            title="No videos created yet"
            description="Start your first video production from a topic, creative brief, or project template."
            action={
              canProduce ? (
                <Link to="/create">
                  <Button variant="primary" size="md">
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    <span>Create video</span>
                  </Button>
                </Link>
              ) : undefined
            }
          />
        )
      ) : view === "grid" ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {videos.map((video) => (
            <VideoCard
              key={video.id}
              video={video}
              canRename={canProduce}
              onRename={handleCardRename}
            />
          ))}
        </div>
      ) : (
        <Surface padded="none" className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse text-left">
              <thead>
                {table.getHeaderGroups().map((headerGroup) => (
                  <tr
                    key={headerGroup.id}
                    className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)]"
                  >
                    {headerGroup.headers.map((header) => (
                      <th
                        key={header.id}
                        scope="col"
                        className="px-4 py-3 text-[12px] font-semibold uppercase tracking-[0.04em] text-[var(--color-text-muted)]"
                      >
                        {header.isPlaceholder
                          ? null
                          : flexRender(header.column.columnDef.header, header.getContext())}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody className="divide-y divide-[var(--color-border)]">
                {table.getRowModel().rows.map((row) => (
                  <tr
                    key={row.id}
                    className="transition-colors hover:bg-[var(--color-surface-subtle)]"
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="px-4 py-3 align-middle">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Surface>
      )}

      {/* Footer pagination */}
      {videos.length > 0 || offset > 0 ? (
        <div className="flex flex-col gap-3 border-t border-[var(--color-border)] pt-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[13px] text-[var(--color-text-muted)] tabular-nums">
            {videos.length > 0 ? (
              totalCount !== null ? (
                <>
                  Showing <span className="font-medium text-[var(--color-text)]">{rangeStart}–{rangeEnd}</span>{" "}
                  of <span className="font-medium text-[var(--color-text)]">{totalCount}</span> videos
                </>
              ) : (
                <>
                  Showing <span className="font-medium text-[var(--color-text)]">{rangeStart}–{rangeEnd}</span>
                </>
              )
            ) : (
              "No items on this page"
            )}
          </p>

          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={offset <= 0 || videosQuery.isFetching}
              onClick={() => updateParam({ offset: String(Math.max(0, offset - PAGE_SIZE)) })}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              <span>Previous</span>
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={!hasMore || videosQuery.isFetching}
              onClick={() => updateParam({ offset: String(offset + PAGE_SIZE) })}
            >
              <span>Next</span>
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>
      ) : null}

      {/* Rename dialog for List view rows */}
      <Dialog
        open={Boolean(renameTarget)}
        onOpenChange={(open) => {
          if (!open) setRenameTarget(null);
        }}
      >
        <DialogContent
          title="Rename video"
          description="Updates the display title across Home, My videos, Review, and Notifications without changing your script or approval checksum."
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitListRename();
            }}
            className="space-y-3"
          >
            <div>
              <label htmlFor="list-video-rename" className="mb-1.5 block text-[14px] font-medium">
                Video display title
              </label>
              <Input
                id="list-video-rename"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                maxLength={200}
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
                pending={renameMutation.isPending}
                pendingText="Saving..."
              >
                Save title
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
