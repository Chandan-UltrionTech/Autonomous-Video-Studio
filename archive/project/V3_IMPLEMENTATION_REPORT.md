# V3 implementation report

The creator journey now starts on Home with recent projects and a New video action. Create guides the user through the brief, project media and production settings. The same production, review and publishing routes remain available.

| Area | Status | Implementation and evidence |
|---|---|---|
| Creator workspace | verified | `app.tsx`, `overview.tsx`, `production.tsx` and `projects.tsx` add a creator navigation group, recent projects, a guided single-page brief, tab-local drafts, setup check, job deep links and a focused project editor view. |
| References | verified | `references.tsx` uses the real project and media routes. Edge uploaded and previewed a PNG through the isolated Linux inspector, saved creative guidance, restored selection after reload and queued a job carrying the exact project and asset IDs. |
| Reference delivery | fixture-verified | `reference_delivery.py` resolves opted-in normalized stills for the supported OpenAI research model. The test checks the outbound image bytes against the uploaded asset hash. Coding receives text observations. Job and version records retain the representations and rights. Video and audio use text observations in the main coding workflow. Direct generation retains its separate authorized-media path. |
| Skills | fixture-verified | The Skills library exposes the installed Motion hierarchy package. A selected job freezes version and SHA-256. The OpenAI coding fixture confirms that its guidance reaches the provider request. Selecting an incompatible coding provider is rejected. |
| Activity and Inbox | verified locally and with browser fixtures | `review.tsx` projects recorded stages, timestamps and safe recovery actions. Production records retain identifiers and detailed evidence. `app.tsx` and `ui.tsx` surface immediate feedback alongside durable events and read state. |
| Timeline editor | verified | `editor.tsx` uses integer frames for seek, timeline and clip inspector. The live local run played a seeded MP4, planned a basic edit, rendered a new immutable revision with a different media hash and replayed its parent. Revision selection persists in the URL. |
| Connected-model edit planning | fixture-verified failure handling | The plan response identifies basic or model planning. An explicitly requested model failure returns a provider error. Test coverage verifies the safe failure contract. Live provider work remains blocked. |
| Review and release | fixture-verified | Browser and backend tests retain exact-version hash and destination checks. Actual local artifact QA and authenticated preview were exercised. Live publication requires OAuth and explicit approval. |
| Release source export | verified | Recovered the repository's fail-closed exporter structure from the local archive, restored missing-source detection and preview allowlisting, and passed all five original export regressions. |

No database migration was added. The V3 request and response additions are optional and keep the existing v1 paths. The browser test for sign-out now targets the renamed Home heading. The existing editor test asserts the visible Basic rules mode and still requires an executed revision.

See [verification](V3_VERIFICATION.md), [known limitations](V3_KNOWN_LIMITATIONS.md) and the [CEO walkthrough](CEO_DEMO_GUIDE_V3.md).

The still-image adapter uses the documented Responses vision format and only enables the model whose image modality was checked. The installed skill uses the Agent Skills front matter format with an AVS-owned, prose-only policy. [OpenAI vision guide](https://developers.openai.com/api/docs/guides/images-vision), [GPT-5.4 mini modalities](https://developers.openai.com/api/docs/models/gpt-5.4-mini), [Agent Skills specification](https://agentskills.io/specification)
