# Creative production benchmark

Use the same prompt, authorization, output profile, and spend cap for each backend under comparison. Record requested and applied settings, immutable source and MP4 digests, renderer and model, attempt count, completion time, model usage, provider cost status, and the observable report. Cost remains unknown when the provider supplies no charge or usable metering.

| Case | Prompt or direction | Evidence to collect |
|---|---|---|
| Mascot | Explain firefly bioluminescence with wing motion, changing expressions, and a glowing abdomen. | Character identity across scenes, source implementation, legible labels, and timing against narration. |
| Doodle | Teach the water cycle through an evolving hand-drawn diagram. | Stroke reveals, arrow continuity, label readability, and the appearance of each new concept. |
| Motion comics | Follow a detective through a rainy station and reveal a clue in the final panel. | Panel transitions, visual continuity, dialogue timing, and clarity of the reveal. |
| Animated documentary | Explain how an old lighthouse signaled through coastal fog. | Establishing shot, historical source provenance, scale, and image-to-audio pacing. |
| Custom | Animate how a zipper closes with an exploded view of the slider and teeth. | Mechanism-specific source, coherent motion, silhouette readability, and shot diversity. |
| Narration-heavy | Explain the difference between weather and climate in short, information-dense scenes. | Measured stem durations, audible sentences, speech-slot fit, and caption synchronization. |
| Dense captions | Show three distinct labels and a multiline caption while a diagram changes. | Text overlap, contrast, caption size and safe areas in representative portrait frames. |
| Complex transitions | Move between a train map, platform detail, and moving train with motivated transitions. | Frame continuity, timing, source-artifact identity, and narration gaps at cuts. |

For each result, use FFprobe to record streams, duration, dimensions and frame rate. Decode every frame and the full audio stream. Compare caption times and stem durations with the production plan. Inspect opening, middle, ending, and transition frames. Have reviewers describe hook effectiveness, narrative coherence, composition, continuity, motion and audio clarity in separate notes.

## Initial measured samples

On 2026-12-12, both existing local manual and Autopilot fixture outputs under `.studio-data/upgrade-verification-2026-12-12/` decoded end to end. Each is 6.000 s, 377,497 bytes, portrait 720 × 1280 H.264 at 24 fps with 48 kHz AAC audio. They share a controlled fixture project and represent a single mascot animation. The earlier fixture run inspected a frame from each output. Paid model cost and the remaining creative cases have no measured results yet.

Three equally spaced frames from the mascot fixture show readable opening text and a changing firefly glow and wing angle. The six authored catalog demonstrations are 4.000 s, 480 × 320, 24 fps, and silent H.264. All decoded end to end, and their posters were inspected. These measure catalog playback and illustrate motion styles. Managed-agent creative-quality evaluation remains pending.

## LangGraph comparison on fixture transport

On 2026-12-13, the legacy and graph cases in `test_documentary_fact_check_corroboration_and_legacy_vs_langgraph_benchmark` both completed Web Canvas rendering and technical QA. Queue-to-immutable-version wall time from the disposable database was 9.65 s for legacy and 8.81 s for LangGraph. Each engine ran once. The timings include fixture transport and local rendering. Production latency, cost and comparative creative quality remain unmeasured.

The selective revision case produced two 12.000 s portrait MP4s. Both decoded fully with FFmpeg. Four frames sampled from each showed the changed first scene and the preserved second scene. The test independently checked that the second scene reused both its source artifact and its render hash.
