import { useState } from "react";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";

export interface CutEditorProps {
  parentVersionId: string;
  parentSha256: string;
  defaultCta?: string;
  videoSrc?: string;
  duration?: number;
  onSaveDraft: (payload: {
    start_ms: number;
    end_ms: number;
    crop_mode: "center_crop" | "reflow_table";
    caption_mode: "burn_in" | "srt_only";
    cta_text: string;
    subtitle: string;
  }) => void;
}

export function CutEditor({ videoSrc, duration, parentVersionId, parentSha256, defaultCta = "Save this for your next AI meeting.", onSaveDraft }: CutEditorProps) {
  const [startSec, setStartSec] = useState(90);
  const [endSec, setEndSec] = useState(135);
  const [cropMode, setCropMode] = useState<"center_crop" | "reflow_table">("center_crop");
  const [captionMode, setCaptionMode] = useState<"burn_in" | "srt_only">("srt_only");
  const [ctaText, setCtaText] = useState(defaultCta);
  const [subtitle, setSubtitle] = useState("");
  const [error, setError] = useState("");

  const durationSec = endSec - startSec;

  const handleSave = () => {
    if (!Number.isFinite(durationSec) || startSec < 0 || (duration !== undefined && endSec > duration)) {
      setError("Select a range within the parent master.");
      return;
    }
    if (!ctaText.trim()) {
      setError("Add a closing action.");
      return;
    }
    if (durationSec < 30 || durationSec > 60) {
      setError(`Vertical cuts must be 30–60 seconds (currently ${durationSec}s).`);
      return;
    }
    setError("");
    onSaveDraft({
      start_ms: Math.round(startSec * 1000),
      end_ms: Math.round(endSec * 1000),
      crop_mode: cropMode,
      caption_mode: captionMode,
      cta_text: ctaText.trim(),
      subtitle: subtitle.trim(),
    });
  };

  return (
    <Surface padded="md" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Vertical cut editor (9:16)</h3>
          <p className="text-[12px] text-[var(--color-text-muted)]">
            Parent {parentVersionId.slice(0, 8)} · hash {parentSha256.slice(0, 12)} · window {durationSec}s
          </p>
        </div>
        <span className="rounded border border-[var(--color-border)] px-2 py-0.5 text-[11px] font-medium">
          Human phone review required
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="space-y-1 text-[12px]">
          <span className="font-medium">In point (seconds)</span>
          <Input
            aria-label="In point (seconds)"
            type="number"
            min={0}
            value={startSec}
            onChange={(e) => setStartSec(Number(e.target.value))}
          />
        </label>
        <label className="space-y-1 text-[12px]">
          <span className="font-medium">Out point (seconds)</span>
          <Input
            aria-label="Out point (seconds)"
            type="number"
            min={1}
            value={endSec}
            onChange={(e) => setEndSec(Number(e.target.value))}
          />
        </label>
        <label className="space-y-1 text-[12px]">
          <span className="font-medium">Portrait framing</span>
          <SelectNative
            aria-label="Portrait framing"
            value={cropMode}
            onChange={(e) => setCropMode(e.target.value as "center_crop" | "reflow_table")}
          >
            <option value="reflow_table">Stack left and right table panels</option>
            <option value="center_crop">Center crop</option>
          </SelectNative>
        </label>
        <label className="space-y-1 text-[12px]">
          <span className="font-medium">Captions</span>
          <SelectNative
            aria-label="Captions"
            value={captionMode}
            onChange={(e) => setCaptionMode(e.target.value as "burn_in" | "srt_only")}
          >
            <option value="burn_in">Burn-in safe area</option>
            <option value="srt_only">Sidecar WebVTT</option>
          </SelectNative>
        </label>
      </div>

      <label className="block space-y-1 text-[12px]">
        <span className="font-medium">Opening subtitle (first three seconds)</span>
        <Input value={subtitle} maxLength={100} onChange={e=>setSubtitle(e.target.value)} />
      </label>
      {videoSrc && startSec >= 0 && durationSec > 0 && (
        <figure className="space-y-2">
          <div className="relative mx-auto aspect-[9/16] max-w-[270px] overflow-hidden rounded-lg bg-black">
            <video key={startSec+"-"+endSec} aria-label="Portrait excerpt" controls playsInline preload="metadata"
              className={"h-full w-full "+(cropMode==="center_crop" ? "object-cover" : "object-contain")}
              src={videoSrc+"#t="+startSec+","+endSec}
              onPlay={e=>{const v=e.currentTarget; if(v.currentTime<startSec || v.currentTime>=endSec) v.currentTime=startSec;}}
              onTimeUpdate={e=>{
                const v=e.currentTarget;
                if(v.currentTime>=endSec) v.pause();
                const cue=v.parentElement?.querySelector("output");
                if(cue) cue.hidden=v.currentTime<startSec || v.currentTime>=startSec+3;
              }} />
            <output className="pointer-events-none absolute inset-x-[10%] bottom-[22%] break-words bg-black/80 text-center text-sm text-white">{subtitle}</output>
          </div>
          <figcaption className="text-xs">{cropMode==="center_crop" ? "Center crop" : "Full table reference before reflow"} · Draft subtitle placement</figcaption>
        </figure>
      )}
      <label className="block space-y-1 text-[12px]">
        <span className="font-medium">Single closing action</span>
        <Input aria-label="Single closing action" value={ctaText} onChange={(e) => setCtaText(e.target.value)} />
      </label>

      <p className="text-xs">New campaign cuts use the logo saved in Weekly outcomes. Check the rendered child before approval.</p>
      {error && (
        <p role="alert" className="text-[12px] text-[var(--color-danger-ink)]">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
        <span className="text-[12px] text-[var(--color-text-muted)]">
          Viewport preview checks layout only; verify subtitles, logo contrast, and audio on a real phone before release.
        </span>
        <Button onClick={handleSave}>Save cut draft</Button>
      </div>
    </Surface>
  );
}
