## Offline preparation (2026-12-17)

Current spending allowance is zero. No live runs or human ballots are scheduled. The offline plan includes empty asset digest lists, attempt counts to fill in after dispatch and an explicit null for unknown cost. Match assets and tools before blinding. Keep generation attempts separate from the three independent replicates. Report individual non-tied preferences, a per-pair majority breakdown, ties, reviewer count and score dispersion. A reviewer note needs a time such as 0:12 in the 45-second video. Use a pseudonymous reviewer ID. Do not put model names, fees or revision identifiers on the review form.

## CP2 final remediation benchmark status (2026-12-16)

No live comparative generation and no human rating occurred in this cycle; the 30-generation register remains at zero real pairs. New local evidence is capability proof only: a third-party skill's executed output drove two distinct rendered parallax scenes (`.studio-data/cp2-final/general-skill-proof/`), and a Manim render ran in a pinned offline image. Neither is creative acceptance. Next step requires a scoped spend authorization for one live capability probe, then a fresh Lake Magadi autonomous run with graph 3.0.0.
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

## Creative Production 2.0 preregistration

Freeze the same brief and 45-second 720 × 1280, 24 fps output for each matched pair. Pin both revisions, model and effort, eligible tools and assets, equal per-job ceiling, and allowed repair budget before dispatch. Record every attempt and failure. Jobs with a changed spending or capability envelope belong in a separate comparison. Budget and run identifiers are pending authorization.

| Case | Locked creative task | Evidence for reviewers |
|---|---|---|
| Lake Magadi | Open with the lake's unusual colors and turn that observation into a grounded scientific mystery. | Timing of the first spatial or causal reveal, distinction between documented observation and reconstruction, payoff. |
| Mascot explainer | Explain firefly bioluminescence through a firefly character with visible wing mechanics and changing reactions. | Character continuity, motivation for each expression, and alignment between action and speech. |
| Animated short story | An apprentice station clock keeper finds a message hidden in a stopped clock and must decide whether to restart it. | Stakes, geography, readable performance, and whether the ending resolves the opening. |
| Cinematic motion graphics | Show how a single printed page becomes a folded pocket map, with a persuasive reveal for a product launch. | Design coherence, typography, intentional cuts, physical movement, and editorial sound. |
| 3D mechanism | Show a hub seating on an axle, then expose the mechanism that transfers torque to the hub. | Depth cues, mechanical legibility, cutaway accuracy, and motion that clarifies the relationship. |

Each case targets three independent generations per version, with at least three blinded reviewers per pair when available. Randomize order and preserve the original mix. Score visual originality (20%), storytelling (20%), hook (15%), motion (15%), audio (10%), editing (10%), continuity (5%) and technical presentation (5%). Use 0 for absent or broken, 1 for major deficiencies, 2 for weak, 3 for competent, 4 for strong and 5 for reference-grade. Record ties and timestamped reasoning. Promotion requires at least 70% preference among non-tied pairs, median creative score of 4/5 or higher, no category median regression, and no critical integrity or rights failures. Generate and review no paid samples until authorization. Completed matched pairs and human ratings currently stand at zero.

### Historical Lake Magadi baseline

The stored hybrid MP4 decoded all 1,080 video frames and the AAC audio stream. Integrated loudness measured −16.3 LUFS and true peak measured −1.5 dBTP. The archived manifest identifies OpenAI Agents `gpt-6-sol` and the source contains eight video-specific JavaScript scene modules. This checkpoint inspected the historical bytes. It made no new provider call. [MP4](../.studio-data/work/1edbe1c3-066d-4b1a-96dd-1cd08416fb39/f42e6ffb-b238-46d5-9e2a-e9516d178e63/render-9003ffa2-fd66-480e-9915-a385c07e5b92/video.mp4) · [Source ZIP](../.studio-data/work/1edbe1c3-066d-4b1a-96dd-1cd08416fb39/f42e6ffb-b238-46d5-9e2a-e9516d178e63/agent_project.zip)

- MP4 SHA-256 `ef62d41a4b3524c7d93db0bbd1c02fe8043685f4d8bd2b9d94ba40e5da25eec9`
- Source SHA-256 `103017d76e20123c6f4c3089a082bf84f22c7144a378ffe3f8a7a1c1d0bb5489`
- At 0–4.48 s the opening holds on the striped lake outline. The location panel enters by 5.97 s and is still the focal point at 9 s. The cause diagram at 20.13 s persists into the 25.67 s sample. At 42.33 s the video returns to nearly the same framing as the hook. The script divides the full video into eight equal slots. These observations motivated a subject-driven opening, causal motion, and a changed visual payoff in the new direction instructions.
- Audio measurements confirm levels and the decoding result. The inspection did not support listening, so performance, intelligibility, and synchronization remain unscored.

### Qualitative creator references

- Grant Sanderson’s Fourier-series lesson builds visual explanations through linked representations of the same motion. Use it to judge whether a shot reveals a mechanism by moving its parts. Sanderson’s lesson is a code-animation reference. [3Blue1Brown lesson](https://www.3blue1brown.com/lessons/fourier-series/)
- Dom the AI Tutor describes delivering motion graphics with Claude Code and Remotion, with word reveals timed to the beat and sound effects mixed under music. Use the published piece to evaluate editorial timing when the blinded comparison runs. The reference workflow is creator-reported. [Published creator example](https://www.youtube.com/watch?v=h0CUYSTkZ7s)
- Aarunverse describes using Claude Code with Three.js for scene geometry and Remotion for cuts. Use the published work as a qualitative reference for depth and camera staging. The reference workflow is creator-reported. [Creator project](https://aarunverse.com/studio/)

## Matched comparison tooling
Run `python quality/matched_benchmark.py plan DIRECTORY` into a new directory. Freeze models, tools, revisions and equal caps before authorized generation. The register tracks 30 jobs. Populate every outcome including failures and exhausted jobs, preserving SHA-256 and absolute local paths to each completed video and source archive. Leave unknown actual costs null. Use only trusted local evidence paths.

Run `python quality/matched_benchmark.py blind DIRECTORY` once. Keep runs.json and private.json private. Check media for identifying overlays and metadata before sharing the public directory. Reviewers independently complete copies of ballot.json with stable pseudonyms, timestamped notes and preference A, B or tie. Save each completed array under reviews/*.json and run `python quality/matched_benchmark.py score DIRECTORY`. Empty or incomplete review sets cannot promote. Numeric checks assume reviewers and evidence were independently authenticated. The script neither validates identities nor submits paid work. Tests use synthetic ballots only. The real register at .studio-data/cont-benchmark/runs.json contains zero completed generations.

## Local continuation evidence

The historical Lake Magadi SHA-256 remained ef62d41a4b3524c7d93db0bbd1c02fe8043685f4d8bd2b9d94ba40e5da25eec9. Reanalysis using studio.media.qa.validate_video on the full file found 12 near-static holds totaling 24.7084 seconds of 45. The map from 5.9583 to 11.25 seconds was the longest. None overlapped 450 ms of detected quiet. Audio activity while an image holds may be deliberate. Review whether the map reveals location, depth or process as the explanation advances.

The six-second firefly proof used fixture writing, critic, speech and source responses. The ring and firefly demonstrations are not comparative generations. The wing path and spring samples enter source from an approved skill. An injected second-render failure returns the previous video. The initial audio fixture had five seconds of quiet after a one-second test signal. The separate music and wing stems eliminated those long quiet intervals and changed measured loudness from -11.9 to -17.2 LUFS. That change establishes signal coverage only. Visible movement consists mainly of takeoff followed by repeated flapping and glow. The fixture does not resolve its narrative premise. No subjective audio or human preference score was recorded.

The full measurement output is stored locally in .studio-data/cont-timeline.json. Failing or passing these measurements does not replace review of the complete video.

## 18 December diagnostic review

Rehashed and decoded the archived MP4 again. See .studio-data/closure18/lake.json and holds.jpg (one midpoint per interval, ordered left to right). No detected quiet overlap. The examples below are review hypotheses, not human ballots. Lack of detectable change alone does not establish intent.

- 0–1.125 and 4.792–5.625 show the lake silhouette and hook. Short holds could allow reading. Keep pending normal-speed review.
- 5.958–11.25 shows the location pin. Highest-priority question is whether the geography advances with the explanation or remains a label. Check the transition from the map to the bands.
- 12.292–14.333 and 14.333–16.667 show similar bands while the words describe a shift. Compare narration onset with the actual color boundary. A progressive reveal could communicate the change better if the shift is absent.
- 17.208–18.125, 18.125–19.125, 19.125–20.833 and 20.833–22.5 show staggered label reveals. Preserve reading time and inspect legibility at mobile size.
- 22.833–25.417 and 25.417–28.125 reuse the diagram while the caveat changes. Review whether the comparison actually illustrates variability.
- 31.25–33.75 shows a layered explanation. A hold could support reading. Verify with audio before recommending a change.

All 30 entries under .studio-data/zero-budget-1217/benchmark/runs.json are pending. PENDING_HUMAN_EVALUATION. No protocol or threshold changes. Motion fixtures and scripted preference reversals do not count as comparative creative generation.

## Offline ballot interface

After blinding, open public/index.html locally. Keep the directory intact. Each reviewer uses their own pseudonym, watches both cuts with sound and scores every criterion independently. Include a timestamp and reasons for the preference. Flag any serious integrity or rights defect and identify it in the notes. The optional critical_issue Boolean field defaults to false for older ballots. A flagged pair blocks promotion even if the weighted scores are high. Keep the original ballots for investigation. Export the completed JSON into the private reviews directory. The form does not upload, autosave or identify reviewers. A reviewer must save before closing. Use the existing score command to inspect per-pair spread, standard deviation and vetoes. Authenticate independent reviewers separately. REVIEWED only describes ballot coverage.

### Offline validation and scoring 1.1

The register still requires 30 runs. Before blinding, verify the source ZIP, decode each MP4 including sound, and check the frozen profile within one frame. Check the entire private register and the public copies again before CLI scoring. Each non-tied pair contributes one majority preference to the 70% threshold. Report individual non-tied votes separately. Numerical creative performance does not resolve pending invoices or authenticate independent reviewers. Unknown costs block budget clearance.
