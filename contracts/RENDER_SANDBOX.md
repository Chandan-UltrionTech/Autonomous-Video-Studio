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
