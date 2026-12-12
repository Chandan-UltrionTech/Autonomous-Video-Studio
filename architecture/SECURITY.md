# Security, privacy, trust and compliance

## Execution security clarified
VIDEO CODING AGENT outputs actual runnable code for each video; therefore treat downloaded source as untrusted and execute it only in a hardened, resource-limited build/render sandbox without provider publishing secrets. Security must protect execution **without** replacing it with a static declarative video renderer. Sandbox restrictive capabilities/dependencies, not creative scene motifs.


## Threat model
Malicious trend/news page prompt injection; compromised LLM output; AI-generated code execution; arbitrary external repository; hostile SVG/audio/media payload; credential disclosure; cross-workspace reads; OAuth token theft; SSRF through media URLs; path traversal in downloaded artifacts; excess provider spending; duplicate publishing; unauthorized approval; malware in generated packages; platform policy breaches.

## Required controls
1. **RBAC and tenancy**: authorization on every API/file/stream, manager vs reviewer vs publisher roles, workspace-scope remote session ownership and audit logs. Secure cookie/OIDC, CSRF protections where relevant, short session lifetime, MFA for approvers/admin.
2. **Secrets**: encrypted at rest via managed secret store/KMS; server-only references; rotation/revocation; never echo tokens, never pass to coding agents or logs; worker obtains short-lived scoped access only when necessary.
3. **Generated-code sandbox**: isolated container/VM, unprivileged UID, no host mounts/socket, read-only base filesystem, bounded CPU/RAM/disk/time, restricted outbound network, dependency allowlist/lockfiles, scan generated artifacts. Do not permit executing arbitrary shell scripts on API host.
4. **Cloud execution isolation**: per-job/workspace environment, provider account scoping, no OAuth publishing tokens injected, restricted network egress, safe artifact handling. Check beta/tool permissions.
5. **Prompt injection**: scraped content is evidence, not instructions. Keep system instructions and trusted contracts separate; sanitize quoted pages; require corroboration and source attribution; no arbitrary tool calls from source text.
6. **SSRF and upload security**: validate URLs and DNS/IP on each fetch, disallow loopback/private/metadata subnets, redirect revalidation, domain allowlist for connectors, max download sizes/media decode sandbox, archive extraction safe paths, file hash and MIME sniffing.
7. **Publishing safety**: enforce immutable approval hash, publisher authorization, authorized account ownership, platform scopes and rate limits. No dry-run labeled published; require actual remote ID and processing completion.
8. **Content trust**: fact-check public health/news/politics, show caveats and links; protect minors/privacy; prohibit unconsented impersonation/voice cloning. Asset licensing and music attribution ledger; AI-generated/disclosure metadata if platform requires.
9. **Operational**: quotas/budgets, concurrency limits, idempotency, backups, least-privilege DB, TLS, signed object URLs with short expiry, retention/deletion flows, dependency security scans.
10. **Incident**: revoke keys, stop all autopilot/publish jobs, investigate audit, rotate secrets, delete compromised agent workspaces, notify affected owners; see runbook.

## OWASP and risk testing
API broken object authorization, authentication, SSRF, rate limiting, unsafe data consumption. Web XSS, CSRF, malicious Markdown and SVG. Sandbox escape risk requires explicit review. Integration tests must show that a generated code project cannot access publishing secrets and a different tenant cannot fetch preview URLs.

## Regulatory and contract review
Meta/YouTube terms, licensed asset catalogs, TTS voice rights, music rights, service-specific data processing, retention and Remotion license need organization signoff before external production use. Product specs do not confer vendor permissions.
