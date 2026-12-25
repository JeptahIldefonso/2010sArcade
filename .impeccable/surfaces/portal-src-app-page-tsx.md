---
version: 2
slug: "portal-src-app-page-tsx"
primary_target: "portal/src/app/(site)/page.tsx"
related_targets:
  - "portal/src/app/(site)/layout.tsx"
  - "portal/src/app/(site)/games/page.tsx"
  - "portal/src/app/(site)/game/[slug]/page.tsx"
  - "portal/src/app/(site)/not-found.tsx"
  - "portal/src/components/PortalChrome.tsx"
  - "portal/src/components/SiteHeader.tsx"
  - "portal/src/components/SiteFooter.tsx"
  - "portal/src/components/HomeHero.tsx"
  - "portal/src/components/GameCard.tsx"
  - "portal/src/components/CatalogBrowser.tsx"
  - "portal/src/components/GameModule.tsx"
  - "portal/src/components/GameStage.tsx"
  - "portal/src/components/Icons.tsx"
  - "portal/src/app/globals.css"
  - "portal/src/app/layout.tsx"
---

# Surface Brief — 2010s Arcade Editorial Paper-and-Ink Adaptation (`/`, `/games`, `/game/[slug]`)

- **Target:** `portal/src/app/(site)/` route group, shared chrome (`PortalChrome`, `SiteHeader`, `SiteFooter`), catalog/game components, `portal/src/app/layout.tsx`, and `portal/src/app/globals.css`.
- **Mode:** `operate`
- **Pinned World:** `id: paper-folds-pleats-deployable-curved-crease-shell` — adapted strictly as a **visual design system** (palette, typography, hairline geometry, arched editorial controls) onto the existing game-platform layout.
- **Audience:** Players revisiting classic 2010s Flash social/strategy games in a modern browser who need immediate scanability to distinguish playable games from preservation-queue titles and choose Guest Play or Google cloud saves.
- **Job:** Deliver a cohesive monochrome cotton-paper and charcoal-ink game platform where navigation, search/filter controls, game launch, and persistent Guest warnings read with calm archival precision — zero architectural showcase widgets or decorative physics.
- **Constraints:** Preserve existing routes (`/`, `/games`, `/game/[slug]`), game launch wiring (`/games/social_empires/`), auth/cookie logic, guest isolation, exact Guest caution banner copy (`role="status"`), and all Playwright `data-testid` / role selectors. Zero banned legacy classes (`.curved-footer`, `.curved-nav-ribbon`, `.curved-nav-svg`, `.shell-canvas-wrap`, `.shell-figure`, `.plate-rail`, `.hero-arc-layer`, `.plates-band`), zero folding disc canvas, zero `Bend` slider or state toggles, zero `Plan & Section` diagrams, zero curved bottom dock.

## Direction contract

- **THESIS:** Classic 2010s Flash preservation dressed in crisp cotton paper, charcoal hairlines, and geometer's italic serif — treating a living game library like a quiet, trustworthy printed catalogue while preserving every familiar storefront workflow.
- **OWN-WORLD:** `id: paper-folds-pleats-deployable-curved-crease-shell` (Editorial Adaptation) — warm cotton-paper body ground (`#fbfaf6` → `#f4f2ec` 54% → `#e8e4da`, with faint multiplicative fiber grain), framed top and bottom by full-width coal chrome (`#1e1e1d` header and footer with `#faf8f3` cream primary ink, `#b7b5ae` muted nav/footer meta 8.13:1 on coal, `#141413` borders), soft black ink (`#141413`), deep charcoal primary surfaces (`#1e1e1d`), muted graphite secondary inks (`#4e4d49`, `#5c5b56` — WCAG AA ≥ 5.36:1 across the paper falloff, 6.08:1 on `#f4f2ec`), crisp 1px charcoal hairlines, subtle graphite offset shadows, `Bodoni Moda` italic serif for display/titles/arched-button labels, `IBM Plex Sans` for tracked uppercase micro-labels/nav/body/controls, and one faint decorative 1px hero compass arc (non-interactive, unobstructed).
- **STORY:** A visitor arrives at a full-width coal header with paper-bright monochrome `10s` mark and italic serif `2010s Arcade`, muted tracked uppercase `HOME` / `GAMES` / `TITLES` links, and a paper-bright circular-arrow `Sign in` control; reads the hairline-framed Guest caution strip; sees the compact italic serif `2010s Arcade` hero beside the indexed Featured Game card (`01` · `Social Empires`), launches straight into the dark-framed Ruffle stage or signs in with Google, browses/filters the 5-title indexed catalog (`01`–`05`, section `01` **“The collection”**) on `/` or `/games`, inspects each game's honest preservation module at `/game/[slug]`, and reaches the full-width coal archival footer.
- **FIRST VIEWPORT:** Sticky 68px coal header (`#1e1e1d` ground, `#faf8f3` ink, 1px `#141413` bottom border, no blur) matching the `Play as Guest` button, with circular paper-bright `10s` monogram + italic serif `2010s Arcade`, muted `#b7b5ae` uppercase `HOME`, `GAMES`, `TITLES ▾` (active link in `#faf8f3` with cream underline), and paper-bright `Sign in` pill with circular arrow badge; parchment-tinted Guest caution strip (`#eae5d8`) directly underneath; compact two-column hero (`1.16fr/0.84fr`, max `3.7rem` gap, `clamp(2.1rem, 3.9vw, 3.3rem)` top padding / `clamp(2rem, 3.4vw, 2.85rem)` bottom padding) with eyebrow label, compact `clamp(2.55rem, 4.3vw, 3.75rem)` italic serif `2010s Arcade` headline (60px at 1440px, 457px-tall hero), crisp lead, solid charcoal arched-top `Play as Guest` button, 1px hairline arched-top `Sign in with Google` button, dot-separated runtime meta line, and right-column Featured Game card (`Social Empires` + `Playable now` + plate `01` + `Open game page` with circular arrow badge) over a single faint 1px compass arc. Catalog section `01` **“The collection”** uses the reduced `clamp(1.7rem, 2.5vw, 2.15rem)` section title.
- **FORM:** `pinned: paper-folds-pleats-deployable-curved-crease-shell` (visual grammar only). Mode: `operate`. Hard exclusions honored: zero 3D/2D folding disc, zero canvas mesh, zero `Bend` slider, zero `Flat/Curving/Stable/Buckled/Reversed` toggles, zero `Invert/Lock/Compare` buttons, zero `Plan & Section` math diagrams, zero curvature readouts, zero curved bottom dock/tray. Game-platform layout, routes, uncropped 16:9 covers, and all E2E contracts preserved.
- **FINISH:** Verify with `npm run typecheck`, `npm run lint`, `npm run test`, `npm run build`, and `npx playwright test` (all 10 existing tests passing); inspect desktop (`1440×1000` full-page) and mobile (`390×844` full-page) captures; update `DESIGN.md`, `PRODUCT.md`, `.impeccable/design.json`, and `brain/STATE.md` (<= 80 lines). Implementation commits `6572ccf` (editorial redesign) and `1f98d05` (coal header/footer chrome).
