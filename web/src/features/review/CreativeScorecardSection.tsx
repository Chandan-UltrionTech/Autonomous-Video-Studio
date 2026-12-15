import { useMemo } from "react";
import { Surface } from "../../design-system/components/Surface";
import { SelectNative, Textarea } from "../../design-system/components/Input";
import { Switch } from "../../design-system/components/Switch";
import { FormField } from "../../design-system/patterns/FormField";

export interface CreativeScorecardInput {
  opening_hook: number;
  story_coherence: number;
  scene_purpose: number;
  originality: number;
  animation_quality: number;
  character_continuity: number;
  motion_continuity: number;
  visual_hierarchy: number;
  typography: number;
  audio_clarity: number;
  music_sfx_appropriateness: number;
  pacing: number;
  ending_quality: number;
  overall_publishability: number;
  reviewer_notes: string;
}

export type CreativeScorecardCriterionKey = Exclude<keyof CreativeScorecardInput, "reviewer_notes">;

export const SCORECARD_CRITERIA: ReadonlyArray<{
  key: CreativeScorecardCriterionKey;
  label: string;
  hint: string;
}> = [
  { key: "opening_hook", label: "Opening hook", hint: "Captures attention in the first 3 seconds." },
  { key: "story_coherence", label: "Story coherence", hint: "Narrative logic flows clearly start to finish." },
  { key: "scene_purpose", label: "Scene purpose", hint: "Every scene earns its runtime." },
  { key: "originality", label: "Originality", hint: "Avoids generic template visuals." },
  { key: "animation_quality", label: "Animation quality", hint: "Motion timing and polish feel intentional." },
  { key: "character_continuity", label: "Character continuity", hint: "Subjects stay consistent across cuts." },
  { key: "motion_continuity", label: "Motion continuity", hint: "Camera and movement transitions align cleanly." },
  { key: "visual_hierarchy", label: "Visual hierarchy", hint: "Focal point is clear without clutter." },
  { key: "typography", label: "Typography", hint: "On-screen text and captions are legible." },
  { key: "audio_clarity", label: "Audio clarity", hint: "Narration is clean, intelligible, and balanced." },
  { key: "music_sfx_appropriateness", label: "Music & SFX appropriateness", hint: "Sound design supports tone without overpowering voice." },
  { key: "pacing", label: "Pacing", hint: "Rhythm fits platform and target duration." },
  { key: "ending_quality", label: "Ending quality", hint: "Closes decisively without abrupt cutoffs." },
  { key: "overall_publishability", label: "Overall publishability", hint: "Ready for audience release as-is." },
];

export const DEFAULT_SCORECARD: CreativeScorecardInput = {
  opening_hook: 4,
  story_coherence: 4,
  scene_purpose: 4,
  originality: 4,
  animation_quality: 4,
  character_continuity: 4,
  motion_continuity: 4,
  visual_hierarchy: 4,
  typography: 4,
  audio_clarity: 4,
  music_sfx_appropriateness: 4,
  pacing: 4,
  ending_quality: 4,
  overall_publishability: 4,
  reviewer_notes: "",
};

export function CreativeScorecardSection({
  enabled,
  onToggle,
  value,
  onChange,
  disabled = false,
}: {
  enabled: boolean;
  onToggle: (next: boolean) => void;
  value: CreativeScorecardInput;
  onChange: (next: CreativeScorecardInput) => void;
  disabled?: boolean;
}) {
  const average = useMemo(() => {
    const sum = SCORECARD_CRITERIA.reduce((acc, item) => acc + value[item.key], 0);
    return (sum / SCORECARD_CRITERIA.length).toFixed(2);
  }, [value]);

  return (
    <Surface muted padded="sm" className="space-y-3 border-[var(--color-border)]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <label
            htmlFor="toggle-creative-scorecard"
            className="text-[14px] font-semibold text-[var(--color-text)] cursor-pointer"
          >
            Creative quality scorecard (14 criteria)
          </label>
          <p className="text-[12px] text-[var(--color-text-muted)]">
            Optional structured 1–5 evaluation attached to your review record.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {enabled ? (
            <span className="tabular-nums rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-0.5 text-[12px] font-semibold text-[var(--color-text)]">
              Avg {average} / 5
            </span>
          ) : null}
          <Switch
            id="toggle-creative-scorecard"
            checked={enabled}
            disabled={disabled}
            onCheckedChange={onToggle}
          />
        </div>
      </div>

      {enabled ? (
        <div className="space-y-4 border-t border-[var(--color-border)] pt-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {SCORECARD_CRITERIA.map((criterion) => {
              const selectId = `scorecard-${criterion.key}`;
              return (
                <div
                  key={criterion.key}
                  className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <label
                      htmlFor={selectId}
                      className="text-[13px] font-medium text-[var(--color-text)]"
                    >
                      {criterion.label}
                    </label>
                    <span className="tabular-nums text-[12px] font-semibold text-[var(--color-primary-ink)]">
                      {value[criterion.key]} / 5
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-[var(--color-text-muted)]">{criterion.hint}</p>
                  <SelectNative
                    id={selectId}
                    disabled={disabled}
                    value={String(value[criterion.key])}
                    onChange={(e) =>
                      onChange({
                        ...value,
                        [criterion.key]: Number(e.target.value),
                      })
                    }
                    className="mt-2 min-h-[36px] text-[13px]"
                  >
                    <option value="5">5 — Exceptional</option>
                    <option value="4">4 — Strong</option>
                    <option value="3">3 — Acceptable</option>
                    <option value="2">2 — Needs work</option>
                    <option value="1">1 — Failing</option>
                  </SelectNative>
                </div>
              );
            })}
          </div>

          <FormField
            label="Scorecard reviewer notes"
            optional
            helper="Up to 2,000 characters summarizing creative strengths or gaps."
          >
            {({ id, describedBy }) => (
              <Textarea
                id={id}
                aria-describedby={describedBy}
                rows={2}
                maxLength={2000}
                disabled={disabled}
                value={value.reviewer_notes}
                onChange={(e) => onChange({ ...value, reviewer_notes: e.target.value })}
                placeholder="Note pacing highlights, visual continuity observations, or typography feedback."
              />
            )}
          </FormField>
        </div>
      ) : null}
    </Surface>
  );
}
