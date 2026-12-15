/**
 * Resilient SSE subscriber with event-ID deduplication, reconnect backoff,
 * and automatic polling fallback when streaming disconnects.
 */
export interface StreamEventEnvelope {
  id: string;
  job_id?: string;
  status: string;
  message: string;
  details?: Record<string, unknown>;
  created_at: string;
}

export interface JobEventStreamOptions {
  url: string;
  onEvent: (event: StreamEventEnvelope) => void;
  onStatusChange: (connected: boolean, lastReceivedAt: string | null) => void;
  onSnapshotRefresh: () => void;
}

export function subscribeJobEvents(options: JobEventStreamOptions): () => void {
  let closed = false;
  let es: EventSource | null = null;
  let retryTimer: number | null = null;
  let fallbackPollTimer: number | null = null;
  let attempt = 0;
  let lastReceivedAt: string | null = null;
  const seenIds = new Set<string>();

  const clearTimers = () => {
    if (retryTimer !== null) {
      window.clearTimeout(retryTimer);
      retryTimer = null;
    }
    if (fallbackPollTimer !== null) {
      window.clearInterval(fallbackPollTimer);
      fallbackPollTimer = null;
    }
  };

  const ensureFallbackPoll = () => {
    if (fallbackPollTimer !== null || closed) return;
    fallbackPollTimer = window.setInterval(() => {
      if (!closed && document.visibilityState !== "hidden") {
        options.onSnapshotRefresh();
      }
    }, 6000);
  };

  const stopFallbackPoll = () => {
    if (fallbackPollTimer !== null) {
      window.clearInterval(fallbackPollTimer);
      fallbackPollTimer = null;
    }
  };

  const connect = () => {
    if (closed) return;
    try {
      es = new EventSource(options.url, { withCredentials: true });
    } catch {
      options.onStatusChange(false, lastReceivedAt);
      ensureFallbackPoll();
      return;
    }

    es.onopen = () => {
      if (closed) return;
      attempt = 0;
      lastReceivedAt = new Date().toISOString();
      stopFallbackPoll();
      options.onStatusChange(true, lastReceivedAt);
    };

    const handleMessage = (raw: MessageEvent<string>) => {
      if (closed) return;
      lastReceivedAt = new Date().toISOString();
      options.onStatusChange(true, lastReceivedAt);
      try {
        const payload = JSON.parse(raw.data) as StreamEventEnvelope;
        const dedupeKey = payload.id ? String(payload.id) : `${payload.status}:${payload.created_at}:${payload.message}`;
        if (seenIds.has(dedupeKey)) return;
        seenIds.add(dedupeKey);
        if (seenIds.size > 1000) {
          const oldest = seenIds.values().next().value;
          if (oldest !== undefined) seenIds.delete(oldest);
        }
        options.onEvent(payload);
      } catch {
        // Ignore heartbeat or non-JSON comment pings while preserving stream status.
      }
    };

    es.addEventListener("job_event", handleMessage as EventListener);
    es.onmessage = handleMessage;

    es.addEventListener("heartbeat", () => {
      if (closed) return;
      lastReceivedAt = new Date().toISOString();
      options.onStatusChange(true, lastReceivedAt);
    });

    es.onerror = () => {
      if (closed) return;
      es?.close();
      es = null;
      options.onStatusChange(false, lastReceivedAt);
      ensureFallbackPoll();
      attempt = Math.min(attempt + 1, 6);
      const delayMs = Math.min(30000, 1500 * Math.pow(2, attempt - 1));
      retryTimer = window.setTimeout(() => {
        if (!closed) {
          options.onSnapshotRefresh();
          connect();
        }
      }, delayMs);
    };
  };

  const onVisibility = () => {
    if (!closed && document.visibilityState === "visible") {
      options.onSnapshotRefresh();
    }
  };
  document.addEventListener("visibilitychange", onVisibility);
  connect();

  return () => {
    closed = true;
    clearTimers();
    document.removeEventListener("visibilitychange", onVisibility);
    es?.close();
    es = null;
  };
}
