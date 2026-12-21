import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CalendarClock, Film, Smartphone } from "lucide-react";
import {
  getGlobalSchedules,
  updateGlobalSchedule,
  type GlobalSchedule,
} from "../../lib/api-client";
import { presentError } from "../../lib/error-messages";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { Switch } from "../../design-system/components/Switch";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";

const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

interface FormatScheduleEditorProps {
  formatClass: "shorts" | "long_form";
  schedule: GlobalSchedule;
  canManage: boolean;
}

function FormatScheduleEditor({ formatClass, schedule, canManage }: FormatScheduleEditorProps) {
  const qc = useQueryClient();
  const [enabled, setEnabled] = useState(schedule.enabled);
  const [timezone, setTimezone] = useState(schedule.timezone);
  const [windowsRaw, setWindowsRaw] = useState(schedule.release_windows.join(", "));
  const [activeDays, setActiveDays] = useState<number[]>(schedule.active_days);
  const [dailyCap, setDailyCap] = useState(String(schedule.daily_cap));
  const [minSpacing, setMinSpacing] = useState(String(schedule.min_spacing_minutes));

  useEffect(() => {
    setEnabled(schedule.enabled);
    setTimezone(schedule.timezone);
    setWindowsRaw(schedule.release_windows.join(", "));
    setActiveDays(schedule.active_days);
    setDailyCap(String(schedule.daily_cap));
    setMinSpacing(String(schedule.min_spacing_minutes));
  }, [schedule]);

  const mutation = useMutation({
    mutationFn: () => {
      const release_windows = windowsRaw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      return updateGlobalSchedule(formatClass, {
        enabled,
        timezone: timezone.trim() || "UTC",
        release_windows,
        active_days: activeDays.length > 0 ? activeDays : [0, 1, 2, 3, 4, 5, 6],
        daily_cap: Math.max(1, Math.min(24, Number(dailyCap) || 1)),
        min_spacing_minutes: Math.max(15, Math.min(2880, Number(minSpacing) || 180)),
      });
    },
    onSuccess: () => {
      toast.success(
        `${formatClass === "shorts" ? "Shorts (9:16)" : "Long-Form (16:9)"} global schedule saved.`
      );
      void qc.invalidateQueries({ queryKey: ["global-schedules"] });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const toggleDay = (day: number) => {
    setActiveDays((prev) =>
      prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day].sort((a, b) => a - b)
    );
  };

  const isShorts = formatClass === "shorts";

  return (
    <Surface padded="md" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          {isShorts ? (
            <Smartphone className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
          ) : (
            <Film className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
          )}
          <div>
            <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
              {isShorts ? "Shorts release schedule (9:16)" : "Long-Form release schedule (16:9)"}
            </h3>
            <p className="text-[12px] text-[var(--color-text-muted)]">
              {isShorts
                ? "Dedicated cadence for YouTube Shorts & Instagram Reels."
                : "Dedicated cadence for YouTube standard & widescreen videos."}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge intent={enabled ? "success" : "neutral"}>{enabled ? "Active" : "Paused"}</Badge>
          <Switch
            checked={enabled}
            disabled={!canManage}
            onCheckedChange={setEnabled}
            aria-label={`Enable ${isShorts ? "Shorts" : "Long-Form"} global schedule`}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <FormField label="IANA timezone" helper="DST transitions handled automatically.">
          {({ id }) => (
            <Input
              id={id}
              disabled={!canManage}
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              placeholder="Asia/Kolkata or America/New_York"
            />
          )}
        </FormField>
        <FormField label="Release windows (HH:MM)" helper="Comma-separated local times.">
          {({ id }) => (
            <Input
              id={id}
              disabled={!canManage}
              value={windowsRaw}
              onChange={(e) => setWindowsRaw(e.target.value)}
              placeholder={isShorts ? "10:00, 15:00, 20:00" : "18:00"}
            />
          )}
        </FormField>
        <FormField label="Daily cap per account">
          {({ id }) => (
            <Input
              id={id}
              type="number"
              min={1}
              max={24}
              disabled={!canManage}
              value={dailyCap}
              onChange={(e) => setDailyCap(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Minimum spacing (minutes)">
          {({ id }) => (
            <Input
              id={id}
              type="number"
              min={15}
              max={2880}
              disabled={!canManage}
              value={minSpacing}
              onChange={(e) => setMinSpacing(e.target.value)}
            />
          )}
        </FormField>
      </div>

      <div className="space-y-1.5">
        <span className="text-[12px] font-medium text-[var(--color-text)]">Active release days</span>
        <div className="flex flex-wrap gap-1.5">
          {DAY_LABELS.map((label, idx) => {
            const active = activeDays.includes(idx);
            return (
              <button
                key={label}
                type="button"
                disabled={!canManage}
                onClick={() => toggleDay(idx)}
                className={
                  active
                    ? "rounded-[6px] border border-[var(--color-primary)] bg-[var(--color-primary-soft)] px-2.5 py-1 text-[12px] font-semibold text-[var(--color-primary-ink)]"
                    : "rounded-[6px] border border-[var(--color-border)] bg-white px-2.5 py-1 text-[12px] font-medium text-[var(--color-text-muted)]"
                }
              >
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {mutation.error ? <ErrorState error={mutation.error} /> : null}

      {canManage ? (
        <div className="flex justify-end pt-1">
          <Button
            type="button"
            variant="outline"
            size="sm"
            pending={mutation.isPending}
            pendingText="Saving..."
            onClick={() => mutation.mutate()}
          >
            Save {isShorts ? "Shorts" : "Long-Form"} schedule
          </Button>
        </div>
      ) : null}
    </Surface>
  );
}

export function GlobalSchedulesPanel({ canManage }: { canManage: boolean }) {
  const query = useQuery({
    queryKey: ["global-schedules"],
    queryFn: getGlobalSchedules,
  });

  if (query.isLoading) {
    return <LoadingState variant="rows" count={2} label="Loading global release schedules" />;
  }
  if (query.error || !query.data) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <CalendarClock className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
        <h2 className="text-[16px] font-semibold text-[var(--color-text)]">
          Global release schedules
        </h2>
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <FormatScheduleEditor
          formatClass="shorts"
          schedule={query.data.shorts}
          canManage={canManage}
        />
        <FormatScheduleEditor
          formatClass="long_form"
          schedule={query.data.long_form}
          canManage={canManage}
        />
      </div>
    </div>
  );
}
