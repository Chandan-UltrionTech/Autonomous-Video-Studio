# USER_JOURNEYS_AND_BOUNDARIES — How the finished product actually behaves

**Status:** Normative. These workflows override any interpretation that makes AVS a composition-only video renderer.

## Journey A: User enters a video prompt
1. The user opens **Create**. Example: "Explain why fireflies glow as an animated mascot story, 45 seconds, English, vertical 9:16." They choose Stage 1 OpenAI and Stage 2 Claude Managed Agents, balanced generation, YouTube and/or Instagram as review-time publishing targets.
2. AVS creates a durable job with validated provider credentials/settings and immutable brief, and opens a trace page. The browser does not run Claude/Codex and never sees secrets.
3. The CREATIVE AGENT obtains appropriate citations, researches claims, writes a satisfying 45-second story, beat sheet, precise screenplay with timed narration, camera movements, character behavior, animation/SFX/music direction, and a detailed **VIDEO CODING AGENT production prompt**. Persist both `video_spec.json` and `director_brief.md`. Show them in the job artifacts.
4. The ORCHESTRATOR sends both outputs, the research context, allowed media/voice assets, and optional reusable code foundation to **the chosen VIDEO CODING AGENT**. Start a real remote coding-agent session. Capture actual ID, events, logs, token/cost/timeout data.
5. The VIDEO CODING AGENT **writes a real scene-specific animation project** (e.g. Remotion/React/Three.js/other explicitly supported runtime); implements the required visual scenes, animated characters/objects, typography, cut timing, audio and SFX synchronization; creates project sources and assets; verifies build; renders MP4 itself if possible.
6. If hosted sandbox cannot render, the VIDEO CODING AGENT provides a fully executable project, lockfile and `render.sh`/documented command. The isolated RENDER WORKER executes **that generated code**, not a canned backend composition. It saves a real, valid MP4. In both cases persist full project and provenance.
7. Technical QA checks streams, timing, dimensions, decode, loudness, black/silent frames, intended scene coverage and source/license flags. Show actual player, logs and artifact files to a human.
8. Reviewer may reject, approve current exact video/metadata/targets, or request timestamped change. Revision instructs the VIDEO CODING AGENT to modify the saved source project (or regenerate it if provider's session was lost); new MP4 version requires fresh approval.
9. After approval, publisher uses server-side OAuth APIs. Store real remote upload/video IDs and final status/URL. No approval means no upload.

## Journey B: User enters genre only
Example: `genre=Mystery`, prompt and topic empty. AVS discovers a suitable, defensible mystery topic under that genre through allowed sources. It tells the user which topic was picked, source evidence and why, then uses the same A.3–A.9 pipeline. **Never reject only because a free-text topic is absent.** If no evidence-backed topic is available, show a truthful no-topic result.

## Journey C: User provides nothing
Only on explicit Autopilot mode or enabled Autopilot schedule, AVS discovers candidate trends, ranks and verifies them, chooses genre/topic/style within configured policies and budget, then runs A.3–A.9 without user input. Human review is always mandatory.

## Journey D: Revision
"At 00:12, mascot reaction is too slow; voice pronunciation wrong." Source and requested changes are persisted. VIDEO CODING AGENT receives prior source bundle, same original directive, updated instructions and assets, and authors a new implementation. Re-render, compute new hash, run QA and require fresh approval. Preserve historical revisions, source code, diffs and costs.

## What Stage 2 is NOT
- NOT `CREATIVE AGENT → fixed scene primitives → backend Python draws a predefined visualization`.
- NOT `cloud agent writes JSON only → backend makes a generic slideshow`.
- NOT `VIDEO CODING AGENT writes an idea/prompts but another module invents the visuals from fixed motifs`.
- NOT static stock-footage assembly as the only implementation.
- NOT the website's **BUILDER AGENT** being restarted for each job.

## What Stage 2 MAY reuse
Boilerplate application/animation project, reusable libraries and character components, licensed asset catalogs, speech provider APIs, prebuilt transitions, production tests, pinned renderer image, project dependency lockfile. A coding agent can choose to adapt them **while writing or modifying actual video-specific executable scene and audio code**.

## Definition of successful video
A downloadable, buildable video project with at least one material generated code file implementing the *requested* scenes; a real MP4 validated with FFprobe; recorded selected cloud session; source-specific audio with synchronized narration/SFX as requested; direct playback in website; and review/publishing safeguards.
