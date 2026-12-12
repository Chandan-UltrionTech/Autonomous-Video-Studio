# Verified implementation references (checked 2026-12-11)

## 2026-12-11 cloud implementation verification
Verified official docs: OpenAI Agents API overview/quickstart (https://developers.openai.com/api/docs/guides/agents-api/overview), Anthropic Claude Managed Agents overview/quickstart (https://platform.claude.com/docs/en/managed-agents/overview). Their managed coding agent sessions can execute code/files, subject to beta eligibility, sandbox and artifact limits. The app must use these programmable APIs; consumer Codex Cloud/Claude Code web products are distinct. Current SDK signatures and privileges must be verified again during integration. These documented capabilities do not prove this repo's exact credentials or successful video rendering.

Use official documentation as authority; verify API versions/terms at time of coding.

## Cloud agent APIs
- OpenAI Agents API Overview: https://developers.openai.com/api/docs/guides/agents-api/overview
- OpenAI Agents API Quickstart: https://developers.openai.com/api/docs/guides/agents-api/quickstart
- OpenAI Agents API Sessions: https://developers.openai.com/api/docs/guides/agents-api/sessions
- OpenAI Hosted Sandboxes: https://developers.openai.com/api/docs/guides/agents-api/environments/openai-hosted
- Claude Managed Agents Overview: https://platform.claude.com/docs/en/managed-agents/overview
- Claude Managed Agents Quickstart: https://platform.claude.com/docs/en/managed-agents/quickstart
- Claude Managed Agents Setup: https://platform.claude.com/docs/en/managed-agents/agent-setup

## Video and publishing
- Remotion Docs: https://www.remotion.dev/docs
- Remotion Licensing: https://www.remotion.dev/docs/license/pricing
- YouTube videos.insert: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert
- YouTube upload guide: https://developers.google.com/youtube/data/guides/uploading_a_video
- YouTube required functionality: https://developers.google.com/youtube/terms/required-minimum-functionality
- YouTube authorization: https://developers.google.com/youtube/data/guides/authentication
- Instagram API: https://developers.facebook.com/docs/instagram-platform/
- Instagram content publishing guide: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/
- Postiz: https://postiz.com/
- MoneyPrinterTurbo reference: https://github.com/harry0703/MoneyPrinterTurbo
- AutoTube reference: https://github.com/girish-kor/AutoTube

## Important cautions
- Managed cloud coding agents and consumer Codex Cloud/Claude Code web accounts are different integration/auth products.
- Anthropic Managed Agents is documented as a beta capability with API headers and eligibility; smoke test account.
- YouTube/Meta OAuth, scopes, app review, quota, required upload features and publishing eligibility are account/version specific.
- Remotion license rules for commercial automated rendering should be checked for your organization.
- Google Trends experimental APIs may require access; a feed/search result isn't proof of trend or claim truth.
- Any source, model, feature, price or URL can change; source metadata must be recorded in product.

## Cloud session/output direct references (verified 2026-12-11)
- https://platform.claude.com/docs/en/managed-agents/sessions
- https://platform.claude.com/docs/en/managed-agents/files
- https://platform.claude.com/docs/en/managed-agents/session-operations
- https://developers.openai.com/api/docs/guides/agents-api/environments/openai-hosted
- See root `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md` for provider-specific caveats and non-negotiable tests.
