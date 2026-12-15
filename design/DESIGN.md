# Creative Control Room

AVS is a workspace for creators, reviewers and production operators. Keep the creative brief, project references and verified media in the main reading column. Use the sidebar for stable destinations and group administrative tools below creator destinations. Preserve existing route and API contracts.

- Geist Variable sets titles, labels and controls. Use sentence case and tabular numerals for time and spend.
- Use warm light neutral surfaces, dark ink and a restrained deep teal for the primary action and selection. Reserve charcoal for the player, red for errors and amber for decisions or interruptions.
- Use a single containment layer, flexible grid tracks and a capped content area. Leave only the frame timeline and data tables horizontally scrollable. Stack editor panels and form columns on narrow screens.
- Buttons have visible focus, native disabled states and action-specific pending labels. Successful uploads require server confirmation. Error states retain the draft. Browser draft data is scoped to the signed-in user and workspace.
- Use actual project media, inspected references and provider data as the visual material. Use a washed neutral surface for empty states. The creation sequence and frame-aligned timeline carry the workspace identity.

## Hallmark baseline

The existing application uses Geist and a deep green action color. Equal-weight navigation, dashboard statistics and separated reference upload interrupt the path to a new video. V3 retains the production engine, the current form contracts and legacy routes while exposing the reference step in Create and improving the editor around actual media.

## Visual & Architecture System (2026-12-15 UX Rebuild)

- **Tokens & Corner Geometry (`web/src/design-system/tokens.css`):** Retains Creative Control Room palette (`--color-canvas: #F7F8F5`, `--color-surface: #FFFFFF`, `--color-surface-muted: #F0F3EF`, `--color-text: #1B2926`, `--color-text-muted: #52646E`, `--color-primary: #185C54`, `--color-primary-hover: #10463E`, `--color-focus: #276EAC`) with strict architectural radii (`4px / 6px / 8px / 10px / 12px / 16px`) and **zero pill (`9999px` / `50%`) shapes** across buttons, badges, tabs, filters, and thumbnails.
- **Design System & Feature Modules (`web/src/`):** Organized into `app/` (`AppShell.tsx`, `AppRoutes.tsx`, `providers.tsx`), `design-system/` (`components/*`, `patterns/*`, `icons.ts`), `lib/` (`api-client.ts`, `query-keys.ts`, `status-presentation.ts`, `error-messages.ts`, `time.ts`, `permissions.ts`, `event-stream.ts`, `validation.ts`), and lazy-loaded route modules under `features/*`. Preserves `/jobs`, `/jobs/:id`, and `/library` deep-link aliases and keeps the existing `HybridEditorPanel` frame/timeline engine (`web/src/editor.tsx`) intact.
- **Verification:** Inspected 24 rendered screenshots under `test-results/ux-screenshots/{desktop,mobile}/` (`1440x900` and `390x844`), verified zero serious/critical `@axe-core/playwright` WCAG 2.2 AA violations across all screens, verified zero pill radii via computed styles, and verified `<=2px` horizontal overflow across `320px–1920px` plus 200% zoom simulation.

## After inspection

Edge rendered the six tracked views at 320, 390, 768, 1280 and 1920 px. The main editor player uses the actual rendered thumbnail. Hallmark reported zero failures and zero warnings after the contrast and control-state pass. Its two poster findings were waived for auxiliary reference and direct-generation clips which have no stored thumbnails. The authenticated Playwright pass supplied the application screenshots.
