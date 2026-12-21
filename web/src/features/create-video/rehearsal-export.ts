import type { UiAspectRatio } from "./types";

export class TimingExportError extends Error {}

type Cue = { text: string; start_seconds: number; end_seconds: number };
const format = "video/webm;codecs=vp8,opus";

export function canExportRehearsal() {
  return typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(format) &&
    typeof AudioContext !== "undefined" && typeof HTMLCanvasElement.prototype.captureStream === "function";
}

function subtitle(ctx: CanvasRenderingContext2D, text: string) {
  const { width, height } = ctx.canvas;
  const max = width * 0.8;
  let size = Math.round(Math.min(width, height) / 16);
  let rows: string[] = [];
  for (; size >= 18; size -= 2) {
    ctx.font = `600 ${size}px system-ui, sans-serif`;
    rows = [];
    let current = "";
    for (const word of text.split(/\s+/)) {
      if (current && ctx.measureText(current + " " + word).width > max) {
        rows.push(current);
        current = "";
      }
      if (current) current += " ";
      for (const letter of word) {
        if (ctx.measureText(current + letter).width > max) {
          rows.push(current);
          current = "";
        }
        current += letter;
      }
    }
    rows.push(current);
    if (rows.length * size * 1.35 <= height * 0.55) break;
  }
  const step = size * 1.35;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const top = height * 0.88 - rows.length * step;
  rows.forEach((line, i) => {
    const w = ctx.measureText(line).width + size * 0.55;
    ctx.fillStyle = "rgba(0,0,0,0.83)";
    ctx.fillRect((width - w) / 2, top + step * i, w, step);
    ctx.fillStyle = "white";
    ctx.fillText(line, width / 2, top + (i + 0.5) * step);
  });
}

/** Only decoded local media enters the recording. No microphone, tab capture or network upload. */
export async function exportRehearsal(clip: string, wav: string, ratio: UiAspectRatio, cues: Cue[],
  signal: AbortSignal, onProgress: (seconds: number) => void): Promise<Blob> {
  if (!canExportRehearsal() || !clip.startsWith("blob:") || !wav.startsWith("data:audio/wav;base64,")) {
    throw new Error("A local video and WebM recording support are required.");
  }
  signal.throwIfAborted();
  const frame = document.createElement("canvas");
  const [w, h] = ratio.split(":").map(Number);
  frame.width = w > h ? 1280 : 720;
  frame.height = frame.width * h / w;
  const ctx = frame.getContext("2d", { alpha: false });
  if (!ctx) throw new Error("Canvas playback is unavailable.");
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.src = clip;
  const sound = new AudioContext();
  const output = sound.createMediaStreamDestination();
  const voice = sound.createBufferSource();
  voice.connect(output);
  const stream = frame.captureStream(24);
  stream.addTrack(output.stream.getAudioTracks()[0]);
  let recorder: MediaRecorder | undefined;
  let animation = 0;
  let timeout = 0;
  const chunks: Blob[] = [];
  try {
    const bytes = Uint8Array.from(atob(wav.split(",")[1]), char => char.charCodeAt(0));
    // A resumed context can report "running" before its first audio callback.
    // Prime the actual output track before starting either media timeline.
    const silence = sound.createConstantSource();
    silence.offset.value = 0;
    silence.connect(output);
    silence.start();
    const spoken = await new Promise<AudioBuffer>((resolve, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
      timeout = window.setTimeout(() => reject(new TimingExportError(
        "The audio clock did not start. Keep the tab active and retry."
      )), 8000);
      void Promise.all([sound.resume(), sound.decodeAudioData(bytes.buffer)]).then(([, buffer]) => {
        if (signal.aborted || sound.state === "closed") return;
        const readyAt = sound.currentTime + 0.12;
        const check = () => {
          if (signal.aborted || sound.state === "closed") return;
          if (sound.currentTime >= readyAt) resolve(buffer);
          else animation = requestAnimationFrame(check);
        };
        check();
      }).catch(reject);
    });
    clearTimeout(timeout);
    signal.throwIfAborted();
    silence.stop();
    voice.buffer = spoken;
    recorder = new MediaRecorder(stream, { mimeType: format, videoBitsPerSecond: 3_000_000 });
    const writer = recorder;
    return await new Promise<Blob>((resolve, reject) => {
      let started = 0;
      let tick = -1;
      const fail = () => reject(new Error("The browser could not finish the video. Check the clip and try again."));
      let stalledAt: number | undefined;
      const draw = () => {
        const t = sound.currentTime - started;
        if (signal.aborted || writer.state !== "recording") return;
        // Narration is the clock. Recover a late decoder without shifting the captions
        // or replaying speech. A short clip holds its final frame.
        const target = Math.min(t, video.duration);
        const drift = !video.ended && Math.abs(video.currentTime - target) > 0.25;
        if (video.readyState < 2 || video.seeking || drift) {
          stalledAt ??= t;
          if (t - stalledAt > 0.75) {
            reject(new TimingExportError("The clip fell behind narration. Close busy tabs or use a smaller clip."));
            return;
          }
          if (drift && !video.seeking && video.readyState >= 1) video.currentTime = target;
          animation = requestAnimationFrame(draw);
          return;
        }
        stalledAt = undefined;
        const scale = Math.min(frame.width / video.videoWidth, frame.height / video.videoHeight);
        const width = video.videoWidth * scale;
        const height = video.videoHeight * scale;
        ctx.fillStyle = "#102836";
        ctx.fillRect(0, 0, frame.width, frame.height);
        ctx.drawImage(video, (frame.width - width) / 2, (frame.height - height) / 2, width, height);
        const cue = cues.find(c => c.start_seconds <= t && t < c.end_seconds);
        if (cue) subtitle(ctx, cue.text);
        if (Math.floor(t * 10) !== tick) {
          tick = Math.floor(t * 10);
          onProgress(t);
        }
        animation = requestAnimationFrame(draw);
      };
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
      timeout = window.setTimeout(fail, (spoken.duration + 12) * 1000);
      video.onerror = fail;
      writer.onerror = fail;
      writer.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      writer.onstop = () => chunks.length ? resolve(new Blob(chunks, { type: "video/webm" })) : fail();
      voice.onended = () => {
        cancelAnimationFrame(animation);
        if (stalledAt !== undefined) {
          reject(new TimingExportError("The last frame could not be synchronized. Retry with a smaller clip."));
          return;
        }
        if (writer.state === "recording") writer.stop();
      };
      void video.play().then(() => {
        signal.throwIfAborted();
        if (sound.state !== "running") {
          reject(new TimingExportError("Audio playback was interrupted. Keep this tab active and retry."));
          return;
        }
        started = sound.currentTime;
        writer.start();
        voice.start();
        draw();
      }).catch(fail);
    });
  } finally {
    voice.onended = null;
    video.onerror = null;
    clearTimeout(timeout);
    cancelAnimationFrame(animation);
    video.pause();
    video.removeAttribute("src");
    video.load();
    if (recorder?.state === "recording") recorder.stop();
    stream.getTracks().forEach(track => track.stop());
    await sound.close();
  }
}
