import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { requestWithMeta } from "../../lib/api-client";
import { Button } from "../../design-system/components/Button";
import { Textarea } from "../../design-system/components/Input";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { RehearsalPlayer } from "./RehearsalPlayer";
import type { UiAspectRatio } from "./types";

type Take = {
  voice: string;
  duration_seconds: number;
  wav_base64: string;
  srt: string;
  warnings: string[];
  cues: { text: string; start_seconds: number; end_seconds: number; words_per_second: number }[];
};

export function LocalRehearsal({ topic, target, aspect }: { topic: string; target: number; aspect: UiAspectRatio }) {
  const [text, setText] = useState("");
  const preview = useMutation({
    mutationFn: async (script: string) => (await requestWithMeta<Take>("/voices/local-rehearsal", {
      method: "POST", body: { schema_version: "1.0.0", text: script },
    })).data,
    retry: false,
    gcTime: 0,
  });
  const take = preview.variables === text ? preview.data : undefined;
  const wav = take ? "data:audio/wav;base64," + take.wav_base64 : "";
  const tooMany = text.split(/\r?\n/).filter(line => line.trim()).length > 5;
  const update = (value: string) => {
    setText(value);
    preview.reset();
  };
  return (
    <details className="rounded-lg border border-[var(--color-border)] p-4">
      <summary className="cursor-pointer text-sm font-semibold">Rehearse narration locally</summary>
      <div className="mt-3 space-y-3 text-sm">
        <p>Try up to five English lines with the server’s system voice. Each line becomes a caption.
          Download your take before leaving this step. Rehearsals are temporary.</p>
        <label className="block" htmlFor="rehearsal-script">Narration lines</label>
        <Textarea id="rehearsal-script" rows={4} maxLength={320} value={text}
          disabled={preview.isPending} onChange={e => update(e.target.value)} />
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" size="sm" variant="outline" disabled={!topic.trim() || topic.length > 320 || preview.isPending}
            onClick={() => update(topic)}>Use topic</Button>
          <Button type="button" size="sm" disabled={!text.trim() || tooMany || preview.isPending}
            pending={preview.isPending} pendingText="Preparing voice…"
            onClick={() => preview.mutate(text)}>Rehearse lines</Button>
          <span>{text.length} / 320</span>
        </div>
        {tooMany && <p role="alert">Use five lines or fewer.</p>}
        {preview.error && <ErrorState error={preview.error} />}
        {take && <>
          <p role="status">{take.voice} · {take.duration_seconds.toFixed(1)} seconds
            {target > 0 && (take.duration_seconds > target
              ? ` · ${(take.duration_seconds - target).toFixed(1)}s over target`
              : ` · ${(target - take.duration_seconds).toFixed(1)}s left`)}</p>
          <RehearsalPlayer wav={wav} cues={take.cues} duration={take.duration_seconds} aspect={aspect} />
          {take.warnings.map(warning => <p key={warning}>{warning}</p>)}
          <div className="flex flex-wrap gap-4 underline">
            <a href={wav} download="rehearsal.wav">Download WAV</a>
            <a href={"data:text/plain;charset=utf-8," + encodeURIComponent(take.srt)}
              download="rehearsal.srt">Download captions</a>
          </div>
        </>}
      </div>
    </details>
  );
}
