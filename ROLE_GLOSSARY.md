# ROLE_GLOSSARY — Mandatory vocabulary and architecture boundary

**Status:** AUTHORITATIVE. Read this before interpreting any reference to an "agent" in this repository. Updated 2026-12-11 following owner clarification and inspection of the in-progress implementation.

## Roles that must never be confused

| Exact role | Who or what | Lives where | Responsibility | Explicitly not responsible for |
|---|---|---|---|---|
| **BUILDER AGENT** | The developer's currently running Codex (or other development agent) | Developer's repository/IDE | Write and maintain the Autonomous Video Studio **application**: web, API, queues, connectors, policies, tests and deployment | Acting as the runtime video creator for all future customer jobs; fabricating cloud results |
| **CREATIVE AGENT** | The user's chosen Stage 1 model/API (OpenAI, Claude, Gemini, etc.) | Invoked by AVS on every production job | Research/verify the topic; write hook, story, detailed scene-by-scene screenplay, voice, sound, camera, movement and coding-agent-directed production prompt | Rendering the video or replacing a real coding agent with a canned template |
| **VIDEO CODING AGENT** | The user's chosen **Stage 2 managed cloud coding agent** (Codex via OpenAI Agents API or Claude via Managed Agents API; authorized SDK runner is optional) | Separate cloud session invoked **by AVS at runtime per video/revision** | Read the creative specification and actually author/update **executable video-specific animation source code**; produce scene implementation, assets, sound design implementation, reproducible project and video/render commands; render in managed environment where capable | Building the AVS website itself; merely selecting preprogrammed motifs; outputting only a `composition.json` as the finished Stage 2 result |
| **RENDER WORKER** | Sandbox-runner/FFmpeg/Remotion/other supported engine | Isolated application-managed compute (when cloud sandbox does not render) | Execute **the VIDEO CODING AGENT's generated project** and produce/reproduce MP4 with truthful applied settings | Invent the animation for the video by ignoring generated source and drawing fixed layouts |
| **ORCHESTRATOR** | FastAPI/backend workers | AVS server | Pass outputs across stages, enforce auth/security, store jobs/artifacts, route remote sessions, recover and report progress | Replace the VIDEO CODING AGENT's creative coding responsibility |
| **REVIEWER** | Human authorized user | AVS UI | Watch the actual MP4 and approve/reject/request revision | Approve a different, later video without fresh approval |
| **PUBLISHING SERVICE** | YouTube/Instagram/Postiz connector | Server-only | Publish the **exact approved immutable media version**, and record the actual remote outcome | Give provider OAuth tokens to generated code; publish before approval |

## Existing successful MANUAL workflow (the reference behavior)
1. The creator and ChatGPT researched an idea and produced a highly detailed creative/director prompt.
2. The creator manually pasted that prompt into Antigravity/Codex.
3. That coding agent **authored the video code and related audio/animation work** and rendered an actual video.
4. A human inspected the finished video and chose whether to publish.

**AVS's job is to AUTOMATE the handoffs in that exact workflow.** Stage 1 replaces the creator/ChatGPT's repetitive scripting work; Stage 2 replaces manually pasting into Antigravity/Codex; Stage 3 formalizes the existing human approval and publishing process.

## Required automated runtime behavior
`User brief / genre only / totally blank Autopilot` → `CREATIVE AGENT prepares grounded, detailed director-level prompt and structured VideoSpec` → `VIDEO CODING AGENT cloud session writes executable, job-specific video source and audio/animation implementation` → `cloud render OR sandbox RENDER WORKER executes that authored source` → `genuine MP4 preview` → `REVIEWER decision` → `PUBLISHING SERVICE`.

For autonomous mode, discovery happens before CREATIVE AGENT; all downstream steps are identical. Genre-only must work even with no topic. An entirely blank request is allowed only under explicit Autopilot settings with valid trend sources.

## Boundary clarification
- A **reusable animation library** or boilerplate starter can be supplied to the VIDEO CODING AGENT. This accelerates coding. It never replaces video-specific source code authored by that agent.
- Backend `composition.json` can be optional metadata/storyboard, **not the sole or decisive generated executable output**.
- Backend `audio.py` or other simple TTS/FFmpeg utilities can be retained as optional fallbacks and QA/mixing infrastructure; they cannot be the mandatory ceiling on narration, music or SFX that the VIDEO CODING AGENT can implement.
- Managed cloud API != consumer Codex Cloud webpage or Claude Code web product. Test API permissions before claiming access. Never control a third-party webpage by undocumented browser automation.
- A self-hosted code runner may be an explicitly selected **runtime Stage 2 provider** only when it still runs a genuine coding-agent loop and authors original project code; a static/template generator may be offered under a separately labeled non-agent product mode, but cannot satisfy VIDEO CODING AGENT acceptance tests.

## Unambiguous words for prompts, code and tests
- Say **BUILDER AGENT** when referring to the current developer tool.
- Say **VIDEO CODING AGENT** when referring to Codex/Claude invoked by the app to author a particular video.
- Say **cloud execution** only with real provider session ID/events/artifacts.
- Say **rendered** only after actual MP4 validation.
- Say **published** only after provider-confirmed remote result.

Conflicts anywhere in older docs MUST be reconciled to this role and output ownership model before implementation.
