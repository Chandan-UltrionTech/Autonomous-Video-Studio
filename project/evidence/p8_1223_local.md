# P8 offline follow-up, 23 December 2026

**ENGINEERING OPEN.** Windows working tree, Graph 3.0.0, schema 0027_campaign_commands unchanged. No migration added, so no new Alembic check. No external calls, account connections, uploads, deployment or pilot. The older full sweep predates these changes. Selections below overlap.

## What this evidence covers

* P3 exercises the real LangGraph worker, leases, chapter cache, preview, QA, promotion and retained export. The managed hybrid path requires a committed Web Canvas runtime. No fallback to an unsupported runtime. Long programs stay disabled by default. The isolated tests substitute the coding workspace, renderer and speech with fixture source, FFmpeg patterns and tones. They cannot establish sandboxed provider authorship, intelligibility or editorial quality.
* P4a pins a cleared S25 upload and span plan, checks current reviewer, rights, revision, workspace and bytes, and inserts an opaque fit in the trusted compositor. Review compares source and final PNGs at measured span midpoints. The four event tags are reviewer annotations. No real invoice footage was used.
* P4b renders a 30-60 s center crop with original audio, WebVTT edits, source lineage and a separate export review set. The browser edits the opening subtitle. Burn-in and table reflow remain draft options. CTA text is retained as metadata. A portrait evidence crop requires renewed inspection.
* P6 groups publications by job, projects redacted account state and preserves unknown visibility. Loopback Playwright uses the built app, API and seeded local records, checks cut creation and inspection, comparison images and a partial release with a reconnect link. Retry execution is tested separately with isolated worker transports. The two-account test preserves YouTube while resuming Instagram. YouTube adapter tests cover lost replies, thumbnail replay, visibility mismatch and revoked authorization. Long Instagram policy is tested separately.

## Reproduction

PowerShell setup for every command

~~~powershell
$env:STUDIO_NO_SPEND='1'
$env:Path="$PWD/.venv/Scripts;$env:Path"
~~~

Initial focused checks each exited 1 before implementation with missing helper imports.

~~~powershell
python -m pytest -q tests/test_program_recovery.py -k long_chapter
python -m pytest -q tests/test_demo_evidence.py -k recording_insert
python -m pytest -q tests/test_campaign_cuts.py -k child_caption
python -m pytest -q tests/test_campaign_distribution.py -k account_projection
~~~

Focused runs below exited 0 unless explicitly marked.

~~~powershell
# 40 passed, 2 skipped
python -m pytest -q tests/test_program_recovery.py tests/test_long_program.py tests/test_preview_and_repair_routing.py tests/test_cp2_workspace_managed.py tests/test_cp2_workspace_service.py tests/test_cp2_runtimes.py tests/test_langgraph_multi_agent.py --tb=short -rs
# 1 passed after promotion changes
python -m pytest -q tests/test_preview_and_repair_routing.py -k managed_program --tb=short
# 28 passed
python -m pytest -q tests/test_hybrid_timeline.py tests/test_cp2_audio_timeline.py tests/test_campaign_bank.py tests/test_demo_evidence.py tests/test_campaign_cuts.py tests/test_campaign_distribution.py tests/test_campaign_approval.py tests/test_no_spend.py --tb=short -rs
# Exit 1, 45 passed, 3 skipped, loopback teardown failed after a peer reset
python -m pytest -q tests/test_campaign_cuts.py tests/test_campaign_browser.py tests/test_cp2_graph.py tests/test_cp2_evaluation.py tests/test_campaign_approval.py tests/test_demo_evidence.py tests/test_release_reservations.py -rs --tb=short
# 4 passed with disposable PostgreSQL 18.3
python -c "import sys,os,subprocess;sys.path.insert(0,'project/evidence');from p8_claim_race import with_cluster;sys.exit(with_cluster(lambda _,dsn: subprocess.call([sys.executable,'-m','pytest','-q','tests/test_release_reservations.py','--tb=short','-rs'],env=dict(os.environ,STUDIO_TEST_POSTGRES_DSN=dsn))))"
# 19 passed, 1 skipped
python -m pytest -q tests/test_youtube.py tests/test_instagram.py tests/test_campaign_distribution.py tests/test_cp2_assets.py::test_s3_parity_multipart_immutability_and_restart -rs --tb=short
# Exit 1, 14 passed, old fixture declared synthetic instead of an uploaded input
python -m pytest -q tests/test_campaign_browser.py tests/test_campaign_cuts.py tests/test_campaign_bank.py tests/test_campaign_offline_journey.py tests/test_demo_evidence.py tests/test_program_recovery.py --tb=short -rs
# 58 passed after correcting fixture type and closing the browser page before server shutdown
python -m pytest -q tests/test_campaign_offline_journey.py tests/test_demo_evidence.py tests/test_campaign_browser.py tests/test_campaign_cuts.py tests/test_campaign_distribution.py tests/test_campaign_approval.py tests/test_youtube.py tests/test_instagram.py tests/test_campaign_bank.py tests/test_program_recovery.py tests/test_no_spend.py tests/test_production_profiles.py tests/test_screenwriter_dialogue.py tests/test_long_program.py --tb=short -rs
# Build passed with bundle size warning, 27 unit and 2 Playwright passed
npm --prefix web run build
npm --prefix web run test:unit
npm --prefix web run test -- campaign-bank.spec.ts campaign-media.spec.ts --workers=1
~~~

Skip reconciliation

* test_cp2_runtimes Manim and test_cp2_graph[manim] each lack a pinned STUDIO_MANIM_IMAGE on this host.
* test_cp2_runtimes Remotion and test_cp2_graph[remotion] each lack a pinned licensed STUDIO_REMOTION_IMAGE here. Earlier Linux evidence is historical.
* test_release_reservations lacked STUDIO_TEST_POSTGRES_DSN. Rerun above passed with a temporary cluster.
* test_cp2_assets multipart immutability and restart lacks both AVS_TEST_MINIO_IMAGE and a local minio executable. Still open.

Live gates remain separate. Real isolated code generation, original cleared footage, editorial and phone review, connected account permissions, processing and observed publication need independent evidence and any required authorization. No pilot is authorized.

## Final focused selections and retained restart media

~~~powershell
# Exit 0, 6 passed including real loopback UI
python -m pytest -q tests/test_campaign_distribution.py tests/test_campaign_browser.py tests/test_multiplatform_delivery.py --tb=short -rs
# Exit 1 before guard, the long master reached the isolated mock transport
python -m pytest -q tests/test_instagram.py -k long_master --tb=short
# Exit 0, 24 passed after enqueue and release checks
python -m pytest -q tests/test_instagram.py tests/test_youtube.py tests/test_multiplatform_delivery.py tests/test_campaign_distribution.py tests/test_campaign_approval.py --tb=short -rs
# Exit 0 each
ruff check backend tests quality
git diff --check
~~~

The restarted L1 test interrupted after three renders. Six bounded chapters (30, 60, 120, 90, 60, 30 seconds) reached review, with separate child jobs and delivery hashes for 90-135 and 210-255 seconds. Local copies under .studio-data/p8-offline-1223/test_l1_managed_worker_restart0 were checked against database SHA-256 values. FFprobe measured H.264/AAC, 1280x720 at 24 fps for 390 s (9360 frames) and two 360x640 at 30 fps for 45 s (1350 frames each). Fixture patterns differ by chapter duration.

~~~powershell
$dir='.studio-data/p8-offline-1223/test_l1_managed_worker_restart0'
Get-ChildItem -LiteralPath $dir -File | Get-FileHash -Algorithm SHA256
# per MP4
ffprobe -v error -show_entries stream=codec_name,width,height,duration,nb_frames,r_frame_rate -of csv "$dir/video.mp4"
~~~

~~~
210000-captions.vtt c865b9f07173344f57cdc68feb7143af310a5cd0130826a3802cf7ffc5542e5e
210000-video.mp4 3e77049010b0911c880a1d278bccf7834d65b0130fa5bc0eeac56f2afe4142be
90000-captions.vtt 72962b027cff89d50363b69067ad0636e2cff88be69ba12a9da47dffa089b2f2
90000-video.mp4 8421d0ca4df6f82244017a3263cb6bdd79fb05082a0b254af2c717efc7a4f43a
agent_project.zip 78cf051916f697143c4aa44ed7a780f5ec62c6459fc54cbe4920e521a37ff7aa
captions.vtt 77b14b24c8e2229296c92f11182c2d8e351b0b42ffff8aca88cc74bd2da23036
production-manifest.json 02b4883412d3e9cefc855b91f6e9c7d0917e6ad5256f9bc47292bb597e605fea
program-plan.json a98455edb469a278c08bf8b61154c04b88ff8cb3aef20ff096021fea6edd63fa
project.zip 0df459ad1fb20fe258986b2bf0057139fcd0b1d35833939cf9dc5b9ff703fc92
qa.json 320b916937a3c8bf997f4879af1579b654abbbb57c9c6fefd1324d633b1777f7
video.mp4 9bd5d6bc5cc410462a4efd8766e27abac65446af002f957385c345cf2cd7137d
~~~

## Worker reliability checks

* `python -m pytest -q tests/test_cp2_graph.py -k "l1_managed_worker and narration" --tb=short` initially exited 1. The recorded critique also targeted chapter 5. The test now checks the exact rerender sequence against that separate repair.
* `python -m pytest -q tests/test_cp2_graph.py -k l1_managed_worker --tb=short` exited 1 (1 passed, 1 failed). Narration passed. Concurrent initial authoring finished out of order. Compare the first six chapter IDs independent of completion order, retaining the strict render sequence.
* `python -m pytest -q tests/test_cp2_graph.py -k l1_managed_worker --tb=short -x` initially exited 1 (restart passed, narration failed with FileNotFoundError writing the pending MP4). The empty staging directory had disappeared. The cause of removal is unknown. Recheck the output directory immediately before exclusive export.
* `python -m pytest -q tests/test_preview_and_repair_routing.py -k managed_program --tb=short` repeated with explicit empty-stage removal, exit 0 (1 passed). Source, project, master, chapter reuse and caption checks remained enabled.

The earlier passing edited case is retained in .studio-data/p8-offline-1223/test_l1_managed_worker_narrati0. At 30 seconds the subtitle changed to "List workflows". Captions SHA-256 `47e1e93f189e0f255559ae94a703f38c669864ca8f303db28849810022794322`, agent project `3ce03c48505d1e8d9b869aa19ccf84989f692d6cbf5990d53f846919b0edf603`. The fixture tone and pattern ignore the spoken text, so the MP4 hash is unchanged across narration edits. This verifies invalidation and reauthoring only.

After the staging fix, `python -m pytest -q tests/test_cp2_graph.py -k l1_managed_worker --tb=short -x` exited 1 in 1414.45 s. Restart passed, but the edited case remained generating with WORKER_INTERRUPTED. Elapsed time exceeded the 600 s worker lease. The cause of the delay is unconfirmed. The isolated rerun `python -m pytest -q tests/test_cp2_graph.py -k "l1_managed_worker and narration" --tb=short` exited 0 in 186.67 s (1 passed, 13 deselected) without a lease change.

## 24 December 2026 final repeat

`python -m pytest -q tests/test_cp2_graph.py -k l1_managed_worker --tb=short -x` exited 0 in 276.94 s (2 passed together, 12 deselected). Lease and QA thresholds unchanged. All 11 retained restart files matched the SHA-256 ledger on recheck. This repeat covers the two normal fixture runs, without simulating a host suspension.
