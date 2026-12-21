# Production continuation report

## Scope and initial evidence

This checkpoint extends the existing application and the separate speech upgrade. The [gap matrix](REMAINING_GAPS.md) records the initial status and acceptance criteria. The fresh baseline returned 79 backend passes with the PostgreSQL case skipped, 11 browser passes, and a successful production build. The initial migration chain through `0007_voice_audio_platform` passed on both disposable database engines.

## Release and security work

| Defect | Root cause and resolution | Evidence |
|---|---|---|
| Exposed administrator credential | The README edit removed the text while the credential remained in history and still matched one administrator hash in the local database. Added an interactive, workspace-specific reset that revokes only that administrator's sessions and writes an audit event. | Read-only hash audit and disposable reset regression. The actual account awaits owner-authorized rotation. |
| Incomplete source backup | The exporter used the Git index to define source and skipped eligible working-tree additions and missing tracked files. It now lists those omissions and stops by default. An explicit tracked-only override retains content and path validation and atomic replacement. | Fixture tests cover missing and untracked sources, sensitive-file exclusion, links, working-tree changes, and preservation of the previous ZIP. Actual checkout preflight reported unstaged intended files. |
| Windows image inspector | Windows discovery selected Docker's extensionless script. The launcher now resolves `docker.exe`. | Built the repository runtime image and passed authenticated PNG, MP4, and WAV uploads through the real isolated Linux container. The image, range-read checks, and commands are recorded in the ledger. |
| Stale handoff | Historical milestone entries disagreed on database head and Realtime status. | The current handoff identifies the audio upgrade, schema head, and per-capability readiness. The ledger retains historical evidence. |

## Accounting

- Added an administrator-scoped ledger view with workspace, project and job filters, stage/provider/model, known attempt lineage, cost basis, outcome, dates, search, sorting, grouping, server-side pagination, and CSV. The summary covers the full filtered ledger. Migration `0008_usage_reporting` adds workspace/date and job/date indexes.
- The Usage page and project deep link show provider reports, observed usage-derived values, estimates, unknown charges, and reserved budgets separately. Unknown costs are null. Reservation figures describe admitted job ceilings, including work with unresolved charges. Older records without an attempt identity remain unassigned.
- Revisions now check the project budget as well as the workspace budget. Project admission accounts for each job's larger exposure when metered costs exceed its reservation.
- Managed-session checkpoints reconcile into an existing usage row, preserve changed charge observations, retain charges when a later poll lacks billing data, and reconcile the in-flight allowance using authoritative completed-session cost. The broader per-operation reconciliation and completed-project settlement for all providers remain pending.
- Verified with a mixture of providers, a failed attempt, a real zero, unknown cost, cross-workspace denial, a blocked revision, and an end-to-end CSV check. A disposable 10,000-record SQLite run returned a 40-row page and the correct full aggregate of USD 200.

## Production references

- Extended the MediaAsset pipeline to bounded H.264 MP4 and WAV/MP3 inputs, retaining still-image behavior, private storage, range playback, rights declarations, normalized previews, and digests. Real container tests exercised PNG, H.264 MP4, WAV and MP3. The video fixture verified a sampled change at one second.
- Audio and video facts enter the creative request. Video observation includes size, duration, frame rate, audio presence, sampled changes and representative timestamps. Visual-change timestamps are approximate. Source bytes stay in project storage.
- Operators can save accepted or rejected interpretations. Revisions are appended transactionally, with stale updates rejected. Jobs snapshot the measured facts and accepted interpretations when queued.
- During creative-plan review, producers can assign selected references to existing scenes and regenerate while retaining scene IDs and timing. Provider request fixtures demonstrate targeted observed facts and notes. Browser tests demonstrate submitting those assignments. Actual creative adherence with live models, automated semantic interpretation, and reuse of uploaded footage remain open.

## Preserved production and live status

The full suite returned 88 passes with real Docker and both migration engines enabled. A subsequent focused reference run returned seven passes with the expanded visual-change and MP3 fixtures. The browser suite returned 13 passes and the frontend build and static checks passed. The regression suite exercised the existing source-authored fixture, native Chromium and FFmpeg, manual review, Autopilot, speech-provider fixtures, and publication approval policy. The separate voice registry, provider capabilities, casting, and immutable narration paths still use their original contracts.

Added a zero-generation provider metadata smoke command. Its default plan runs without a network request. With explicit `--execute`, it uses the named workspace connection for metadata reads. A valid metadata result establishes read access and model visibility. Live generation output, actual provider billing, and public release require separate evidence. The credential-using branch was not run.

## Deployment and next work

Apply the locked dependencies and migrations through `0008_usage_reporting` after pairing the database and object-store backups. Run reference validation on the intended Linux image and rotate the affected local administrator credential under owner authorization. Retain the existing launch gates.

The outstanding product milestones are the controlled self-managed coding backend, direct video generation, measured managed-versus-self-managed comparisons, hybrid timelines and composition, source and footage editing, notification queue and sound, broader creative QA and performance, and authorized live release proof. This checkpoint produced no direct-provider clip or hybrid edit artifacts. [Verification ledger](VERIFICATION.md) · [Operator guide](../operations/PRODUCT_GUIDE.md)
