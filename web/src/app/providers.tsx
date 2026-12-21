import { createContext, useContext, useEffect, useMemo, useRef, type ReactNode } from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Toaster, toast } from "sonner";
import {
  ApiError,
  request,
  type EnrichedNotification,
  type Identity,
  type NotificationPreferences,
} from "../lib/api-client";
import { queryKeys } from "../lib/query-keys";
import { TooltipProvider } from "../design-system/components/Tooltip";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (failureCount, err) => {
        if (err instanceof ApiError && [400, 401, 403, 404, 409, 410, 422].includes(err.status)) {
          return false;
        }
        return failureCount < 1;
      },
    },
  },
});

function isMediaPlaying(): boolean {
  if (typeof document === "undefined") return false;
  const media = Array.from(document.querySelectorAll<HTMLMediaElement>("video, audio"));
  return media.some((el) => !el.paused && !el.ended && el.readyState > 2);
}

function playNotificationChime(kind: string): void {
  if (isMediaPlaying()) return;
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(kind.includes("failed") || kind.includes("blocked") ? 440 : 660, ctx.currentTime);
    gain.gain.setValueAtTime(0.035, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.16);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.17);
  } catch {
    // Browser autoplay policies can block ungesture-initiated audio; degrade quietly.
  }
}

interface SessionContextValue {
  identity: Identity | null;
  isLoading: boolean;
  isUnauthenticated: boolean;
  unreadActionCount: number;
  unreadTotalCount: number;
  notifications: EnrichedNotification[];
  signOut: () => Promise<void>;
  refreshSession: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used inside StudioProviders");
  }
  return ctx;
}

function SessionBridge({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const seenNotificationIds = useRef<Set<number> | null>(null);

  const meQuery = useQuery({
    queryKey: queryKeys.me(),
    queryFn: () => request<Identity>("/me"),
    refetchInterval: query => query.state.data?.spending_control ? 15_000 : false,
    retry: false,
  });

  const authenticated = Boolean(meQuery.data && !meQuery.isError);

  const notificationsQuery = useQuery({
    queryKey: queryKeys.notifications({}),
    queryFn: () => request<EnrichedNotification[]>("/notifications"),
    enabled: authenticated,
    refetchInterval: authenticated ? 20_000 : false,
  });

  const noticePrefsQuery = useQuery({
    queryKey: [...queryKeys.notificationsRoot(), "settings"],
    queryFn: () => request<NotificationPreferences>("/notification-preferences"),
    enabled: authenticated,
  });

  useEffect(() => {
    const list = notificationsQuery.data;
    if (!list) return;
    if (seenNotificationIds.current === null) {
      seenNotificationIds.current = new Set(list.map((n) => n.id));
      return;
    }
    const fresh = list.filter((n) => !seenNotificationIds.current?.has(n.id) && !n.read);
    for (const item of list) seenNotificationIds.current.add(item.id);
    if (fresh.length === 0) return;

    const prefs = noticePrefsQuery.data;
    if (!prefs || prefs.toasts) {
      const latest = fresh[fresh.length - 1];
      if (latest.category === "needs_action" || latest.kind.includes("failed") || latest.kind.includes("blocked")) {
        toast.warning(latest.title, { description: latest.message });
      } else {
        toast.info(latest.title, { description: latest.message });
      }
    }
    if (prefs?.sound_alerts && !prefs?.quiet_mode) {
      playNotificationChime(fresh[fresh.length - 1].kind);
    }
  }, [notificationsQuery.data, noticePrefsQuery.data]);

  const notifications = notificationsQuery.data ?? [];
  const unreadTotalCount = useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications]
  );
  const unreadActionCount = useMemo(
    () =>
      notifications.filter(
        (n) =>
          !n.read &&
          (n.category === "needs_action" ||
            n.kind.includes("review") ||
            n.kind.includes("blocked") ||
            n.kind.includes("failed") ||
            n.kind.includes("budget"))
      ).length,
    [notifications]
  );

  const signOut = async () => {
    try {
      await request("/auth/logout", { method: "POST" });
    } finally {
      seenNotificationIds.current = null;
      await qc.cancelQueries();
      qc.removeQueries({
        predicate: (q) => q.queryKey[1] !== "me",
      });
      qc.setQueryData(queryKeys.me(), null);
      await qc.invalidateQueries({ queryKey: queryKeys.me() });
    }
  };

  const refreshSession = async () => {
    await qc.invalidateQueries({ queryKey: queryKeys.me() });
  };

  const isUnauthenticated =
    meQuery.isError && meQuery.error instanceof ApiError && meQuery.error.status === 401;

  const value: SessionContextValue = {
    identity: meQuery.data ?? null,
    isLoading: meQuery.isLoading,
    isUnauthenticated,
    unreadActionCount,
    unreadTotalCount,
    notifications,
    signOut,
    refreshSession,
  };

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function StudioProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <SessionBridge>{children}</SessionBridge>
        <Toaster
          position="bottom-right"
          toastOptions={{
            className:
              "!rounded-[10px] !border !border-[var(--color-border)] !bg-[var(--color-surface)] !text-[var(--color-text)] !shadow-[var(--shadow-md)] !font-sans",
          }}
        />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
