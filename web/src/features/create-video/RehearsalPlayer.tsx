import { canExportRehearsal, exportRehearsal, TimingExportError } from "./rehearsal-export";
import { useEffect, useRef, useState } from "react";
import type { UiAspectRatio } from "./types";
import { Button } from "../../design-system/components/Button";

type Line = { text: string; start_seconds: number; end_seconds: number; words_per_second: number };

export function RehearsalPlayer({ wav, cues, duration, aspect }: {
  wav: string; cues: Line[]; duration: number; aspect: UiAspectRatio;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const footage = useRef<HTMLVideoElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [clip, setClip] = useState("");
  const [issue, setIssue] = useState("");
  const [clock, setClock] = useState(0);
  const [videoLength, setVideoLength] = useState(0);
  const [ratio, setRatio] = useState(aspect);
  const [width, height] = ratio.split(":").map(Number);
  const current = cues.findIndex(c => c.start_seconds <= clock && clock < c.end_seconds);
  const captions = "WEBVTT\n\n" + cues.map(c =>
    `${stamp(c.start_seconds)} --> ${stamp(c.end_seconds)}\n${c.text.replaceAll("&", "&amp;").replaceAll("<", "&lt;")}\n`
  ).join("\n");

  useEffect(() => () => { if (clip) URL.revokeObjectURL(clip); }, [clip]);
  useEffect(() => {
    const player = audio.current!;
    const video = footage.current;
    let frame = 0;
    function sync() {
      cancelAnimationFrame(frame);
      const time = player.currentTime;
      setClock(time);
      if (video && video.readyState >= 1 && Number.isFinite(video.duration)) {
        const position = Math.min(time, Math.max(0, video.duration - 0.04));
        if (Math.abs(video.currentTime - position) > (player.paused ? 0.01 : 0.12)) video.currentTime = position;
        video.playbackRate = player.playbackRate;
        if (player.paused || time >= video.duration) video.pause();
        else if (video.paused && !video.ended) {
          void video.play().catch(error => {
            if (error.name !== "AbortError") setIssue("Video playback failed. Try another local clip.");
          });
        }
      }
      if (!player.paused) frame = requestAnimationFrame(sync);
    }
    const events = ["play", "pause", "seeked", "ratechange", "ended"];
    events.forEach(event => player.addEventListener(event, sync));
    video?.addEventListener("loadedmetadata", sync);
    sync();
    return () => {
      cancelAnimationFrame(frame);
      events.forEach(event => player.removeEventListener(event, sync));
      video?.removeEventListener("loadedmetadata", sync);
      video?.pause();
    };
  }, [clip]);

  function choose(file?: File) {
    setVideoLength(0);
    setIssue("");
    setClip("");
    if (!file) return;
    if (!["video/mp4", "video/webm"].includes(file.type)) {
      setIssue("Choose an MP4 or WebM file.");
      return;
    }
    setClip(URL.createObjectURL(file));
  }

  return <section aria-label="Caption timing" className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <strong>Caption timing</strong>
      <select aria-label="Preview aspect ratio" className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1"
        value={ratio} onChange={event => setRatio(event.target.value as UiAspectRatio)}>
        {["9:16", "16:9", "1:1", "4:5"].map(value => <option key={value}>{value}</option>)}
      </select>
    </div>
    <div className="mx-auto relative overflow-hidden rounded-xl bg-[var(--color-stage-deep)] text-white"
      style={{ aspectRatio: `${width}/${height}`, width: `min(100%, ${330 * width / height}px)`, containerType: "inline-size" }}>
      {clip && <video key={clip} ref={footage} src={clip} muted playsInline preload="auto" aria-hidden="true"
        className="absolute inset-0 h-full w-full object-contain"
        onLoadedMetadata={e => setVideoLength(e.currentTarget.duration)}
        onError={() => { choose(); setIssue("The browser cannot decode this clip. Choose a different file."); }} />}
      <div aria-hidden="true" className="absolute inset-[8%] border border-dashed border-white/35 rounded-sm" />
      <span className="absolute top-2 left-2 bg-black/60 rounded px-2 py-0.5 text-xs tabular-nums">{clock.toFixed(2)}s</span>
      {current >= 0 && <div data-testid="caption-preview" className="absolute bottom-[12%] left-[9%] right-[9%] max-h-[70%] overflow-auto break-words text-center font-semibold leading-snug">
        <span className="box-decoration-clone rounded bg-black/80 px-1">{cues[current].text}</span>
      </div>}
    </div>
    <audio ref={audio} className="w-full" controls aria-label="Local voice rehearsal" src={wav} />
    <div aria-hidden="true" className="relative h-2 rounded-lg bg-[var(--color-surface-muted)]">
      {cues.map((cue, i) => <span key={i} className="absolute h-full rounded bg-[var(--color-primary)]"
        style={{ left: `${100 * cue.start_seconds / duration}%`, width: `${100 * (cue.end_seconds - cue.start_seconds) / duration}%`,
          opacity: i === current ? 1 : 0.45 }} />)}
    </div>
    <ol>{cues.map((cue, i) => <li key={i}>
      <button type="button" className="flex w-full items-baseline gap-2 rounded px-2 py-2 text-left hover:bg-[var(--color-surface-muted)] aria-current:bg-[var(--color-primary-soft)]"
        aria-current={current === i ? "true" : undefined} aria-label={`Seek to line ${i+1}: ${cue.text}`}
        onClick={() => {
          if (audio.current) audio.current.currentTime = cue.start_seconds + Math.min(0.01, (cue.end_seconds - cue.start_seconds) / 2);
        }}>
        <span className="shrink-0 tabular-nums">{cue.start_seconds.toFixed(2)}s</span>
        <span className="min-w-0 break-words">{cue.text}</span>
      </button>
    </li>)}</ol>
    <div className="flex flex-wrap items-center gap-3">
      <input type="file" ref={input} hidden accept="video/mp4,video/webm" aria-label="Local timing clip"
        onChange={e => { choose(e.target.files?.[0]); e.target.value = ""; }} />
      <Button type="button" variant="outline" size="sm" onClick={() => input.current?.click()}>
        {clip ? "Replace local clip" : "Try with local video"}
      </Button>
      {clip && <Button type="button" variant="ghost" size="sm" onClick={() => choose()}>Remove clip</Button>}
      <a className="underline" href={"data:text/vtt;charset=utf-8," + encodeURIComponent(captions)} download="rehearsal.vtt">
        Download WebVTT
      </a>
    </div>
    {clip && <TimingExport key={clip + ratio} clip={clip} wav={wav} ratio={ratio} cues={cues}
      duration={duration} pause={() => audio.current?.pause()} />}
    <p className="text-xs text-[var(--color-text-muted)]">Select a line to seek. Video stays in this browser and plays muted. Changing the preview shape leaves the draft unchanged.</p>
    {videoLength > 0 && videoLength < duration && <p role="status">The clip ends {(duration - videoLength).toFixed(1)}s before the voice. Its last frame will hold.</p>}
    {issue && <p role="alert">{issue}</p>}
  </section>;
}

function stamp(seconds: number) {
  return new Date(Math.round(seconds * 1000)).toISOString().slice(11, 23);
}

function TimingExport({ clip, wav, ratio, cues, duration, pause }: {
  clip: string; wav: string; ratio: UiAspectRatio; cues: Line[]; duration: number; pause: () => void;
}) {
  const active = useRef<AbortController | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [url, setUrl] = useState("");
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);

  async function save() {
    if (active.current) return;
    pause();
    const controller = new AbortController();
    active.current = controller;
    setError("");
    setUrl("");
    setElapsed(0);
    try {
      const result = await exportRehearsal(clip, wav, ratio, cues, controller.signal, setElapsed);
      if (!controller.signal.aborted) setUrl(URL.createObjectURL(result));
    } catch (error) {
      if (!controller.signal.aborted) setError(error instanceof TimingExportError
        ? error.message : "Could not record the preview. Keep this tab visible and try a different clip.");
    } finally {
      active.current = null;
      setElapsed(null);
    }
  }

  if (!canExportRehearsal()) return <p>WebM recording is unavailable in this browser.</p>;
  return <div className="space-y-2">
    <p className="text-xs">Local WebM preview with narration and captions. Keep this tab visible during recording.</p>
    <div className="flex flex-wrap items-center gap-3">
      {elapsed === null ? <Button type="button" size="sm" onClick={save}>Export timing video</Button> : <>
        <span role="status">{elapsed.toFixed(1)} of {duration.toFixed(1)} seconds</span>
        <Button type="button" size="sm" variant="outline" onClick={() => active.current?.abort()}>Cancel export</Button>
      </>}
      {url && <a href={url} className="underline" download="rehearsal.webm">Download WebM</a>}
    </div>
    {error && <p role="alert">{error}</p>}
  </div>;
}
