import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  Check,
  CheckCheck,
  Info,
  Settings,
  X,
} from "lucide-react";
import { request, type EnrichedNotification } from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { presentError } from "../../lib/error-messages";
import { formatDateTime, formatRelativeTime } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Surface } from "../../design-system/components/Surface";
import { SegmentedFilter } from "../../design-system/components/Tabs";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";

type NoticeTab = "needs_action" | "updates" | "all";

function isActionItem(n: EnrichedNotification): boolean {
  return (
    n.category === "needs_action" ||
    n.kind.includes("review") ||
    n.kind.includes("blocked") ||
    n.kind.includes("failed") ||
    n.kind.includes("budget")
  );
}

export function NotificationsPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<NoticeTab>("needs_action");

  const query = useQuery({
    queryKey: queryKeys.notifications({}),
    queryFn: () => request<EnrichedNotification[]>("/notifications"),
  });

  const markReadMutation = useMutation({
    mutationFn: (id: number) => request(`/notifications/${id}/read`, { method: "PUT" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const dismissMutation = useMutation({
    mutationFn: (id: number) => request(`/notifications/${id}/dismiss`, { method: "PUT" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const markAllMutation = useMutation({
    mutationFn: () => request("/notifications/read-all", { method: "PUT" }),
    onSuccess: () => {
      toast.success("All notifications marked as read.");
      void qc.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const allItems = query.data ?? [];
  const actionItems = useMemo(() => allItems.filter(isActionItem), [allItems]);
  const updateItems = useMemo(() => allItems.filter((n) => !isActionItem(n)), [allItems]);

  const visibleItems = tab === "needs_action" ? actionItems : tab === "updates" ? updateItems : allItems;
  const unreadCount = useMemo(() => allItems.filter((n) => !n.read).length, [allItems]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Notifications"
        subtitle="Milestones, review requests, and alerts grouped cleanly by video without repetitive worker noise."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {unreadCount > 0 ? (
              <Button
                variant="outline"
                onClick={() => markAllMutation.mutate()}
                pending={markAllMutation.isPending}
                pendingText="Updating..."
              >
                <CheckCheck className="h-4 w-4" aria-hidden="true" />
                <span>Mark all read</span>
              </Button>
            ) : null}
            <Link to="/settings?section=notifications">
              <Button variant="outline">
                <Settings className="h-4 w-4" aria-hidden="true" />
                <span>Alert preferences</span>
              </Button>
            </Link>
          </div>
        }
      />

      <SegmentedFilter
        ariaLabel="Notification groups"
        value={tab}
        options={[
          { value: "needs_action", label: `Needs action (${actionItems.length})` },
          { value: "updates", label: `Updates (${updateItems.length})` },
          { value: "all", label: `All (${allItems.length})` },
        ]}
        onChange={(v) => setTab(v)}
      />

      {query.isLoading ? (
        <LoadingState variant="rows" count={5} label="Loading workspace notifications" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : visibleItems.length === 0 ? (
        <EmptyState
          icon={<Bell className="h-5 w-5" aria-hidden="true" />}
          title={tab === "needs_action" ? "Nothing requires your decision" : "No notifications in this view"}
          description={
            tab === "needs_action"
              ? "When a script is ready for approval, a video finishes rendering, or a provider needs attention, it will appear here."
              : "Workspace activity alerts appear here as videos advance."
          }
          action={
            tab !== "all" && allItems.length > 0 ? (
              <Button variant="outline" onClick={() => setTab("all")}>
                View all alerts
              </Button>
            ) : undefined
          }
        />
      ) : (
        <Surface padded="none" className="divide-y divide-[var(--color-border)]">
          {visibleItems.map((item) => {
            const actionNeeded = isActionItem(item);
            return (
              <div
                key={item.id}
                className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between"
              >
                <div className="flex min-w-0 items-start gap-3">
                  <div
                    className={
                      actionNeeded
                        ? "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)]"
                        : "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] text-[var(--color-info)]"
                    }
                  >
                    {actionNeeded ? (
                      <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Info className="h-4 w-4" aria-hidden="true" />
                    )}
                  </div>
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {!item.read ? <Badge intent="brand">Unread</Badge> : null}
                      <span className="text-[15px] font-semibold text-[var(--color-text)]">
                        {item.video_title || item.title}
                      </span>
                      {item.grouped_count && item.grouped_count > 1 ? (
                        <Badge intent="neutral">{item.grouped_count} grouped events</Badge>
                      ) : null}
                    </div>
                    <p className="text-[14px] text-[var(--color-text)]">{item.message}</p>
                    <p className="text-[12px] text-[var(--color-text-muted)]">
                      {formatRelativeTime(item.created_at)} · {formatDateTime(item.created_at)}
                    </p>
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {item.job_id ? (
                    <Link to={`/videos/${item.job_id}`}>
                      <Button variant={actionNeeded ? "primary" : "outline"} size="sm">
                        <span>Open video</span>
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    </Link>
                  ) : null}
                  {!item.read ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label="Mark notification read"
                      onClick={() => markReadMutation.mutate(item.id)}
                      disabled={markReadMutation.isPending}
                    >
                      <Check className="h-4 w-4" aria-hidden="true" />
                      <span>Read</span>
                    </Button>
                  ) : null}
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label="Dismiss notification"
                    onClick={() => dismissMutation.mutate(item.id)}
                    disabled={dismissMutation.isPending}
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </div>
              </div>
            );
          })}
        </Surface>
      )}
    </div>
  );
}
