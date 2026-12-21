import { useState } from "react";
import { Link } from "react-router-dom";
import { Film, FolderKanban, MoreHorizontal, Pencil, Play } from "lucide-react";
import { safeMedia, type VideoSummary } from "../../lib/api-client";
import { cn } from "../../lib/cn";
import { presentStyleLabel, presentVideoStatus } from "../../lib/status-presentation";
import { formatElapsed, formatRelativeTime } from "../../lib/time";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Dialog, DialogContent, DialogFooter } from "../components/Dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../components/DropdownMenu";
import { Input } from "../components/Input";
import { StatusBadge } from "../components/StatusBadge";
import { Surface } from "../components/Surface";

export interface VideoCardProps {
  video: VideoSummary;
  canRename?: boolean;
  onRename?: (id: string, nextTitle: string) => Promise<void>;
  onOpenEditor?: (id: string) => void;
}

export function VideoThumbnail({
  src,
  alt,
  aspectRatio,
  durationSeconds,
  readyToPlay,
}: {
  src?: string | null;
  alt: string;
  aspectRatio?: string | null;
  durationSeconds?: number | null;
  readyToPlay?: boolean;
}) {
  const [errored, setErrored] = useState(false);
  const safeSrc = !errored ? safeMedia(src ?? undefined) : undefined;
  const isPortrait = aspectRatio === "9:16" || aspectRatio === "4:5";

  return (
    <div className="relative aspect-video w-full overflow-hidden border-b border-[var(--color-border)] bg-[var(--color-surface-muted)]">
      {safeSrc ? (
        <img
          src={safeSrc}
          alt={alt}
          loading="lazy"
          onError={() => setErrored(true)}
          className={cn(
            "h-full w-full",
            isPortrait ? "object-contain bg-[var(--color-stage-video)]" : "object-cover"
          )}
        />
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-[var(--color-media-fallback)] px-4 text-center text-[var(--color-text-muted)]">
          <Film className="h-5 w-5 text-[var(--color-primary)]/70" aria-hidden="true" />
          <span className="text-[12px] font-medium">
            {readyToPlay ? "No frame yet" : "Rendering"}
          </span>
        </div>
      )}
      <div className="pointer-events-none absolute inset-x-2 bottom-2 flex items-center justify-between gap-2">
        {aspectRatio ? (
          <span className="rounded-[4px] bg-[var(--color-stage-overlay)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-on-primary)]">
            {aspectRatio}
          </span>
        ) : <span />}
        {durationSeconds != null && durationSeconds > 0 ? (
          <span className="tabular-nums rounded-[4px] bg-[var(--color-stage-overlay)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-on-primary)]">
            {formatElapsed(durationSeconds)}
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function VideoCard({ video, canRename = false, onRename, onOpenEditor }: VideoCardProps) {
  const pres = presentVideoStatus(video.status);
  const [renameOpen, setRenameOpen] = useState(false);
  const [draftTitle, setDraftTitle] = useState(video.display_title);
  const [renamePending, setRenamePending] = useState(false);
  const [renameErr, setRenameErr] = useState<string | null>(null);

  const destination =
    video.status === "awaiting_plan_review" || video.status === "awaiting_review"
      ? `/videos/${video.id}#review`
      : `/videos/${video.id}`;

  const styleLabel = presentStyleLabel((video.config as { style_id?: string } | undefined)?.style_id);
  const readyToPlay = Boolean(video.active_version_id);

  const handleRenameSubmit = async () => {
    const clean = draftTitle.trim();
    if (!clean) {
      setRenameErr("Enter a title for this video.");
      return;
    }
    if (!onRename) return;
    setRenamePending(true);
    setRenameErr(null);
    try {
      await onRename(video.id, clean);
      setRenameOpen(false);
    } catch (err) {
      setRenameErr(err instanceof Error ? err.message : "Could not rename video.");
    } finally {
      setRenamePending(false);
    }
  };

  return (
    <>
      <Surface padded="none" className="group flex flex-col overflow-hidden transition-colors hover:border-[var(--color-border-strong)]">
        <Link
          to={destination}
          aria-label={`Open ${video.display_title}`}
          className="block focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-focus)]"
        >
          <VideoThumbnail
            src={video.thumbnail_url}
            alt={`Preview frame for ${video.display_title}`}
            aspectRatio={video.aspect_ratio}
            durationSeconds={video.duration_seconds}
            readyToPlay={readyToPlay}
          />
        </Link>

        <div className="flex flex-1 flex-col justify-between gap-3 p-4">
          <div className="space-y-2">
            <div className="flex items-start justify-between gap-2">
              <StatusBadge status={video.status} short />
              <div className="flex items-center gap-1">
                {video.latest_version_number ? (
                  <Badge intent="neutral">v{video.latest_version_number}</Badge>
                ) : null}
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button
                      type="button"
                      aria-label={`Actions for ${video.display_title}`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-[6px] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] cursor-pointer"
                    >
                      <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem asChild>
                      <Link to={destination}>
                        <Play className="h-4 w-4" aria-hidden="true" />
                        <span>{pres.nextActionLabel}</span>
                      </Link>
                    </DropdownMenuItem>
                    {canRename && onRename ? (
                      <DropdownMenuItem
                        onSelect={() => {
                          setDraftTitle(video.display_title);
                          setRenameErr(null);
                          setRenameOpen(true);
                        }}
                      >
                        <Pencil className="h-4 w-4" aria-hidden="true" />
                        <span>Rename video</span>
                      </DropdownMenuItem>
                    ) : null}
                    {video.project_id ? (
                      <DropdownMenuItem asChild>
                        <Link to={`/projects/${video.project_id}`}>
                          <FolderKanban className="h-4 w-4" aria-hidden="true" />
                          <span>Open project</span>
                        </Link>
                      </DropdownMenuItem>
                    ) : null}
                    {onOpenEditor ? (
                      <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem onSelect={() => onOpenEditor(video.id)}>
                          <span>Open AI Timeline Editor</span>
                        </DropdownMenuItem>
                      </>
                    ) : null}
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </div>

            <Link
              to={destination}
              title={video.display_title}
              className="block rounded-[4px] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
            >
              <h3 className="line-clamp-2 text-[15px] leading-[1.35] font-semibold text-[var(--color-text)] group-hover:text-[var(--color-primary)]">
                {video.display_title}
              </h3>
            </Link>

            {video.last_event_summary ? (
              <p className="line-clamp-1 text-[13px] text-[var(--color-text-muted)]">
                {video.last_event_summary}
              </p>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-2.5 text-[12px] text-[var(--color-text-muted)]">
            <span className="truncate max-w-[60%]">
              {video.project_name || styleLabel}
            </span>
            <span className="shrink-0">{formatRelativeTime(video.updated_at || video.created_at)}</span>
          </div>
        </div>
      </Surface>

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent
          title="Rename video"
          description="Updates the display title across Home, My videos, Review, and Notifications without changing your script or approval checksum."
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleRenameSubmit();
            }}
            className="space-y-3"
          >
            <div>
              <label htmlFor={`rename-${video.id}`} className="mb-1.5 block text-[14px] font-medium">
                Video display title
              </label>
              <Input
                id={`rename-${video.id}`}
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                maxLength={200}
                hasError={Boolean(renameErr)}
                autoFocus
              />
              {renameErr ? (
                <p role="alert" className="mt-1.5 text-[13px] text-[var(--color-danger-ink)]">
                  {renameErr}
                </p>
              ) : null}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setRenameOpen(false)} disabled={renamePending}>
                Cancel
              </Button>
              <Button type="submit" pending={renamePending} pendingText="Saving...">
                Save title
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
