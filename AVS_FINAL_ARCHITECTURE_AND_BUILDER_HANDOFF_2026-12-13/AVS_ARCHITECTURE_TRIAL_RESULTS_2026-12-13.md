# AVS Architecture Trials — Experimental Evidence

**Date:** 13 December 2026. **Scope:** independently runnable, minimal Python + FFmpeg + SQLite experiments. **These experiments are not integrated into the AVS repository and do not establish live provider or real application correctness.**

## Trial 1 — Aspect adaptation
Generated a synthetic source image containing a circular focal element, converted to 1-second H.264 MP4s using FFmpeg, fully decoded each output, and read dimensions/codec via FFprobe. Approximate circle bounding-box aspect ratio on first decoded frame:

| Variant | MP4 output | Observed circle width/height | Result |
|---|---|---:|---|
| Portrait master | 360×640 | 1.000 | Original shape preserved |
| Naive forced scale | 640×360 | 3.194 | **Rejected**: visible severe distortion |
| Proportional letterbox | 640×360 | 1.000 | Shape preserved, but unused composition area |
| Separate source-authored landscape layout | 640×360 | 1.000 | Shape and landscape layout preserved |

**Architecture consequence:** divergent aspect ratios must be represented at the creative scene/source composition level. An FFmpeg transcode may be sufficient if the layout already supports it; do not assume arbitrary `scale=w:h` creates a new artistic layout.

## Trial 2 — Encoded-media reuse with separate targets
A deterministic render compatibility signature consisting of effective dimensions, fps, codec, bitrate profile and creative layout grouped three logical destinations into two physical encoding groups:
- One encoded portrait master reused across Instagram Reels and YouTube Shorts in the synthetic case **only because actual media-relevant attributes were the same**; their target-specific QA and upload metadata remain distinct.
- One separate landscape master for standard YouTube.

**Architecture consequence:** store each social destination as its own delivery variant; deduplicate bytes only for truly equivalent media fingerprints. If one destination demands different burned-in safe-zone positioning, metadata in-video or audio, its fingerprint differs, requiring a separate physical render.

## Trial 3 — Hypothetical economics
Purely illustrative numbers (not measured AVS/provider tariffs): shared creative work `$3.00`, per-variant operation `$0.35`, three destinations.
- Three full independent pipelines: `$10.05`.
- One shared creative pipeline, three variants: `$4.05`.
- Hypothetical relative saving: **59.70%**.

**Architecture consequence:** the quote engine must charge shared research/coding/audio once, then add only truly incremental destination costs; any apparent saving must be based on real measured invoices to show it as actual savings in production.

## Trial 4 — Concurrency-safe budget reservations
A synthetic SQLite table held a `$10.00` workspace cap. Eight independent threads simultaneously requested `$1.80`; each reservation used a short `BEGIN IMMEDIATE` transaction with capacity check and atomic insert.
- Accepted requests: **5**.
- Rejected requests: **3**.
- Authorized total: **$9.00**, below `$10.00` cap.

**Architecture consequence:** atomic budget reservation prevents overspend under the tested SQLite mechanism. This is not proof for AVS. The builder must exercise true PostgreSQL row locks, multiple independent connections and real concurrent workers after replacing the current global PostgreSQL advisory write lock.

## Trial 5 — Remote acceptance uncertainty
A synthetic journal entry had `state=submitted`, remote ID unknown and acceptance ambiguous. The safe state machine transitioned to `reconcile_or_block`, **not** automatic dispatch. This is a correctness design check, not an actual external provider test.

## Source verification and test limitations
- `python -m compileall -q backend tests migrations` on the extracted snapshot: **passed**.
- `PYTHONPATH=backend python -m pytest -q tests/test_langgraph_multi_agent.py`: **could not collect** because `langgraph` is absent from this independent runner. The supplied repository's own report claims 110 backend and 19 browser fixture passes; those claims are not independently re-run here.
- Frontend `node_modules` was absent in this audit environment. No production frontend build or real OAuth/provider call was performed here.
- Project source is not modified by these trials. They live in `/mnt/data/avs_arch_lab`.

## Reproducible files
- `avs_architecture_trials.py`: Python script generating synthetic source frames, rendering and decoding four H.264 samples, testing target grouping, testing hypothetical economics and simulating eight concurrent reservations.
- `avs_architecture_trial_results.json`: JSON outputs and compact hashes.

## Release requirements resulting from the trials
Require actual 1080×1920 and 1920×1080 source project evidence in the integrated AVS environment, proper FFprobe/full decode, golden visual composition checks, multiple PostgreSQL connections racing on budget and worker leases, and approved live OAuth publishing before claiming public production ready.
