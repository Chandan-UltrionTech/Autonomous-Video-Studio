# AVS render sandbox protocol v1

The trusted API and worker connect to a local Unix socket. The renderer service
has no network, credentials, database, Docker socket, or durable media mounts.
Each render uses a disposable nested Linux namespace and a read-only project.

Requests and responses start with one UTF-8 JSON line of at most 8192 bytes.
`version: 1` is required. A `status` request takes no body and reports the
execution profiles that passed startup probes. A `python_frame` or
`web_canvas` request supplies a byte count, timeout, profile settings and
followed by that many bytes of a ZIP containing regular project files. The
browser uses `index.html` and fixed output names. Python receives an existing
project-relative script and argument vector and can export requested basenames.
Success returns a byte count and a ZIP of regular files. Failures return a
bounded machine-readable code. Both sides enforce independent input and output
limits and reject unknown or duplicate output members.

`GET /api/v1/health/render` returns 200 when the deployed Unix-socket
boundary and both execution profiles pass readiness, and 503 otherwise. Its
response reports each profile separately. The API/database health endpoint
continues to report the availability of the control plane.

### Optional web_canvas evidence v1

The trusted static server records SHA-256 values of complete resources streamed during a successful render in render-reads.json. This optional output is independent of console and project logs. A digest match establishes a browser resource read only. It does not establish perceptual use. No read receipt is inferred for cloud video, remuxing or older runners.
### CP2 local measurement additions v1

For managed graph 3 projects the committed runtime must match the validated project engine. The webgl_three_gsap profile uses web_canvas with the exact reviewed vendor/ files and THREE license. Stage the bundle as inputs. Require the scripts in local render receipts and separate authored executable source. Standalone Manim and Remotion probes do not establish an integrated render path.

Optional inventory sfx_anchors carry scene_id and expected seconds on the production clock. Audio QA sfx_alignment reports actual seconds only for isolated matching onsets within 500 ms. Ambiguous or absent matches have null actual. Technical review uses bounded decoded samples from validated video. Exact repeated moving sequences are evidence for review. Unknown measurements never earn review coverage.

### Graph 3 hybrid motion profile v1 (project manifest 2.0.0)
Full timeline only. Engine manim 0.19.0 uses scene.py and avs-manim SceneName (Cairo without TeX).
Engine remotion 4.0.550 uses src/index.tsx and avs-remotion CompositionId (React 19.2.4).
Read width, height, fps and frames from avs-render.json at project root, regenerated per preview/final.
Use installed dependencies only. No package installation or arbitrary shell. Visual MP4 must match exact frame count,
rate and dimensions. Audio follows the existing AVS stem contract. Requires locked local image and runsc.

### Optional motion socket v1
STUDIO_MOTION_SOCKET names a private Unix socket for the existing render exchange v1.
Status keys manim and remotion contain the available immutable image ID or null. A render request supplies
one of those profiles, matching image, validated identity, width, height, fps, duration and fixed output motion.mp4.
The service accepts no argv, mounts or environment from clients. Server deadlines and limits are independent.
Closing the client cancels guest execution. The service process must have no API or publisher credentials.
