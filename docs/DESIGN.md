---
name: 2010s Arcade — Editorial Paper-and-Ink (Curved Crease Shell Adaptation)
description: Warm cotton-paper and charcoal-ink editorial design system adapted from paper-folds-pleats-deployable-curved-crease-shell onto the preserved 2010s Arcade game-platform layout.
world: "paper-folds-pleats-deployable-curved-crease-shell"
colors:
  paper: "#f4f2ec"
  paper-bright: "#faf8f3"
  paper-card: "#f8f6f0"
  paper-tint: "#ece8df"
  paper-notice: "#eae5d8"
  ink: "#141413"
  ink-charcoal: "#1e1e1d"
  ink-soft: "#32312e"
  ink-secondary: "#4e4d49"
  ink-muted: "#5c5b56"
  stage-bg: "#161615"
  stage-panel: "#1f1f1d"
  stage-border: "#3a3935"
  stage-ink: "#f5f3ed"
  stage-muted: "#b7b5ae"
  live-bg: "#1e1e1d"
  live-ink: "#f5f3ed"
  live-dot: "#c9d9be"
  danger: "#7a231c"
  danger-bg: "#f6e7e4"
typography:
  display:
    fontFamily: "Bodoni Moda, Georgia, serif"
    fontStyle: "italic"
    fontWeight: 400
    lineHeight: 0.96
  headings:
    fontFamily: "Bodoni Moda, Georgia, serif"
    fontStyle: "italic"
    fontWeight: 500
    lineHeight: 1.05
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontWeight: 500
    letterSpacing: "0.14em"
    textTransform: "uppercase"
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontWeight: 400
    fontSize: "0.72rem"
rounded:
  card: "2px"
  tag: "2px"
  button-arch: "50% 50% 2px 2px / 18px 18px 2px 2px"
  badge: "999px"
spacing:
  container: "1320px"
  header-height: "68px"
components:
  header:
    background: "{colors.ink-charcoal}"
    color: "{colors.paper-bright}"
    borderBottom: "1px solid {colors.ink}"
    height: "68px"
    content: "Coal chrome: monochrome 10s mark + italic brand + HOME / GAMES / TITLES + circular-arrow Sign in pill"
  footer:
    background: "{colors.ink-charcoal}"
    color: "{colors.paper-bright}"
    borderTop: "1px solid {colors.ink}"
    content: "Coal 3-column archival footer: italic brand/links, muted stage headers/status readouts, catalog count, illustration/legal note"
  guest-strip:
    background: "{colors.paper-notice}"
    color: "#272622"
    role: "status"
  game-card:
    background: "{colors.paper-card}"
    border: "1px solid rgba(20, 20, 19, 0.22)"
    cover: "16:9 original uncropped illustration"
  primary-button:
    background: "{colors.ink-charcoal}"
    color: "{colors.stage-ink}"
    shape: "Arched top, flat baseline, italic serif label"
    height: "52px"
  secondary-button:
    background: "{colors.paper-bright}"
    color: "{colors.ink}"
    border: "1px solid rgba(20, 20, 19, 0.36)"
    shape: "Arched top, flat baseline, italic serif label"
  game-stage:
    background: "{colors.stage-bg}"
    frame: "960 / 640 iframe stage"
---

# Design System: 2010s Arcade — Editorial Paper & Ink

## Overview

**Visual World:** `id: paper-folds-pleats-deployable-curved-crease-shell` (Editorial Adaptation)

This visual system adapts the **palette, typography, hairline geometry, and arched editorial controls** of the pinned Curved Crease Shell world onto the existing **2010s Arcade** game-platform layout. It is strictly a visual grammar — zero 3D/2D folding disc, zero physics widgets, zero `Bend` slider or state toggles, zero `Plan & Section` math diagrams, and zero curved bottom navigation dock.

Every route (`/`, `/games`, `/game/[slug]`, and 404) shares one serene cotton-paper canvas (`#f4f2ec` / `#fbfaf6` → `#e8e4da` with multiplicative fiber grain), crisp 1px charcoal hairlines, soft black ink (`#141413`), and monochrome-first editorial restraint. The sticky top header and archival footer are full-width **coal chrome** (`#1e1e1d`, matching the `Play as Guest` button) with cream `#faf8f3` ink and muted `#b7b5ae` meta; dark charcoal also fills the inline Ruffle gameplay theatre (`.game-stage`), primary buttons, and live badges. The home hero title and section headings use a deliberately compact scale so the first viewport stays dense and task-focused.

## Colors

### Cotton Paper Ground
- **Paper** `#f4f2ec` — global fallback and scrollbar track (`viewport.themeColor: "#F4F2EC"`).
- **Paper Bright** `#faf8f3` — featured card, dropdown panels, secondary arched buttons, mobile drawer, and primary ink on coal chrome.
- **Paper Card** `#f8f6f0` — catalog game cards, save-mode panels, preservation info panels.
- **Paper Tint** `#ece8df` — media wells and subtle hover washes.
- **Paper Notice** `#eae5d8` — persistent Guest caution strip background.

### Ink & Hairlines
- **Ink** `#141413` — display headlines, primary borders on hover, paper-ground focus rings.
- **Ink Charcoal** `#1e1e1d` — coal sticky header and footer chrome, solid arched primary buttons, live status pill, active filter chip.
- **Ink Soft** `#32312e` — lead paragraphs and primary descriptions.
- **Ink Secondary** `#4e4d49` — secondary copy, card taglines, mobile nav links, meta labels.
- **Ink Muted** `#5c5b56` — eyebrows, micro-labels, plate indexes, meta notes (WCAG AA ≥ 6.08:1 on `#f4f2ec` and ≥ 5.36:1 across the cotton-paper falloff).
- **Hairlines:** `--rule-faint` `rgba(20, 20, 19, 0.12)`, `--rule` `rgba(20, 20, 19, 0.22)`, `--rule-mid` `rgba(20, 20, 19, 0.36)`, `--rule-strong` `#141413`.

### Coal Chrome (Header & Footer)
- **Ground** `#1e1e1d`, full-bleed top and bottom bars with a 1px `#141413` bottom (header) / top (footer) border; no backdrop blur.
- **Primary ink** `#faf8f3` (brand, footer links, active nav, `Playable now` readout — 15.72:1 on coal). **Muted ink** `#b7b5ae` for inactive nav links, footer headings/blurb/statuses/legal (8.13:1 on coal). **Count ink** `#f5f3ed` (15.04:1).
- **Cream hairlines:** nav hover `rgba(245, 243, 237, 0.38)`, footer top divider `rgba(245, 243, 237, 0.18)`, footer game-row rules `rgba(245, 243, 237, 0.14)`.
- **Paper controls on coal:** `Sign in` pill, `Logout`, and mobile menu button sit on `#faf8f3` with `#141413` italic/monochrome ink and a `rgba(245, 243, 237, 0.38)` rim; focus rings switch to `#f5f3ed` (`--focus-dark`) on coal, while `#titles-menu-panel` and `#mobile-nav-panel` keep paper-bright ground, ink text, and `#141413` focus rings.

### Status & Stage
- **Playable now badge:** `#1e1e1d` fill, `#f5f3ed` text, `#c9d9be` dot.
- **In preservation badge:** `rgba(244, 242, 236, 0.94)` fill, `#474641` text, `#7c7b74` dot.
- **Dark Game Stage (`.game-stage`):** `#161615` ground, `#1f1f1d` panel, `#3a3935` frame border, `#f5f3ed` ink, `#b7b5ae` muted meta.
- **Alerts:** `#7a231c` on `#f6e7e4` with `rgba(122, 35, 28, 0.3)` hairline.

## Typography

Loaded via `next/font/google` in `portal/src/app/layout.tsx`:
- **Display & Headings (`--font-display`):** `Bodoni Moda` italic (400/500/600/700) — hero `2010s Arcade`, page `<h1>` (`Games`, game titles), section titles, card titles, footer links, arched button labels, and plate numerals (`01`–`05`, `A`/`B`).
- **Body & Micro-Labels (`--font-body`):** `IBM Plex Sans` (400/500/600) — body prose, descriptions, form fields, and uppercase tracked micro-labels (`HOME`, `GAMES`, `TITLES`, eyebrows, genre tags, status pills, runtime meta).
- **Monospace (Guest ID only):** `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` inside `.stage-guest-id` on the active game stage.
- **Hero title (`.hero-title`):** `clamp(2.55rem, 4.3vw, 3.75rem)` (≈41–60px), Bodoni Moda italic 400, `line-height: 0.94`, `letter-spacing: -0.03em` — compact so `2010s Arcade` reads as a masthead without consuming the first viewport.
- **Section titles (`.section-title`):** `clamp(1.7rem, 2.5vw, 2.15rem)` (≈27–34px), Bodoni Moda italic 400, `line-height: 1.06`, paired with `.section-index` at `1rem`. Home section `01` reads **"The collection"** above the sub *"1 title playable now, 4 more in preservation."* and the right-aligned `View all games` link; section `02` reads **"Two ways to play"**.
- **Page / module titles (`.page-title`, `.game-module-title`):** `clamp(2.9rem, 5.2vw, 4.4rem)` on `/games` and `clamp(2.85rem, 5vw, 4.4rem)` on `/game/[slug]`; distinct from the compact home hero and section titles.

## Signature Components & Geometry

- **Site Header (`.site-header`):** Sticky 68px coal bar (`#1e1e1d` ground, `#faf8f3` ink, 1px `#141413` bottom border, no backdrop blur) echoing the `Play as Guest` button. Left: circular monochrome `10s` monogram (paper-bright gradient) + italic serif `2010s Arcade` in `#faf8f3`. Right group: tracked uppercase `HOME`, `GAMES`, `TITLES ▾` disclosure (`#b7b5ae` resting, `#faf8f3` hover and active underline; paper-bright `#titles-menu-panel` with cover thumbnails, status, and plate numbers `01`–`05`), and a paper-bright `Sign in` pill with `#141413` ink and circular `↗` arrow badge. Cream `#f5f3ed` focus rings on coal; collapses cleanly below 940px to the paper-bright `#mobile-nav-panel` with a circular paper menu button.
- **Guest Caution Strip (`.guest-strip`):** Single persistent `role="status"` bar (`data-testid="guest-caution-banner"`) directly under the header while signed out, displaying the exact copy: *"Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud."*
- **Arched-Top Editorial Buttons (`.btn`):**
  - Primary (`.btn--primary`): solid `#1e1e1d` charcoal with `#faf8f3` italic serif label, arched crown (`border-radius: 50% 50% 2px 2px / 18px 18px 2px 2px`), flat baseline.
  - Secondary (`.btn--paper`): `#faf8f3` fill, 1px hairline border, subtle top inner rule, `#141413` italic serif label, circular `↗` arrow badge where linking outward.
- **Circular Arrow Badge (`.arrow-circle`):** 22px–26px hairline circle housing `ArrowUpRightIcon`, inverting to solid charcoal with cream arrow on parent hover.
- **Cards (`.hero-feature-card`, `.game-card-link`):** Crisp `2px` architectural corners, 1px charcoal hairline borders, uncropped 16:9 covers (`portal/public/games/<slug>/cover.svg`), floating status pill, italic serif title paired with right-aligned plate index (`01`–`05`), clean hairline genre tags, and subtle graphite hover lift.
- **Home Hero Layout (`.home-hero`, `.hero-grid`):** Compact padding `clamp(2.1rem, 3.9vw, 3.3rem) 0 clamp(2rem, 3.4vw, 2.85rem)`, columns `minmax(0, 1.16fr) minmax(0, 0.84fr)` with gap `clamp(2rem, 4.3vw, 3.7rem)`, tightened lead/action/facts spacing, and `.hero-feature-body` padding `0.92rem 1.1rem 1rem`. Stacks to one column at ≤940px with `.hero-feature` capped at `520px`.
- **Home Sections (`.home-section`, `.section-head`):** Section padding `clamp(2.2rem, 3.8vw, 3.4rem)` (`--saves` bottom `clamp(3.2rem, 5.6vw, 4.8rem)`), `.section-head` bottom margin `1.45rem`, heading group with plate index `01`/`02`, muted sub-line, and italic `View all games` text link with circular arrow badge.
- **Hero Compass Line (`.hero-compass-line`):** Single faint, non-interactive 1px SVG arc sweeping behind the hero composition (`pointer-events: none`, `stroke-opacity: 0.1`, dimmed further on mobile). Uses `.hero-compass-line`, never the banned `.hero-arc-layer` class.
- **Archival Coal Footer (`.site-footer`):** Full-bleed coal 3-column footer (`#1e1e1d`, `#faf8f3` primary ink, 1px `#141413` top border) echoing the header and `Play as Guest` button, separated internally by translucent cream hairlines (`rgba(245, 243, 237, 0.18)` / `0.14`), with paper-bright italic serif brand/links, `#b7b5ae` tracked uppercase headings, statuses, blurb, and legal note, `#f5f3ed` catalog count, cream focus rings, and illustration/legal disclosure.

## Hard Exclusions & Invariants

- **NO** 3D/2D folding paper disc, canvas mesh, or interactive physics widget.
- **NO** `Bend` slider, `Flat / Curving / Stable / Buckled / Reversed` toggles, or `Invert / Lock / Compare` buttons.
- **NO** `Plan & Section` math diagrams, curvature readouts, or curved bottom navigation dock/tray.
- **NO** banned legacy classes (`.curved-footer`, `.curved-nav-ribbon`, `.curved-nav-svg`, `.shell-canvas-wrap`, `.shell-figure`, `.plate-rail`, `.hero-arc-layer`, `.plates-band`) or banned text (`Drag disc to bend`, `Plate navigation arc`, `/Curved Crease/`, `/facebook/i`).
- **Keep routes & security intact:** `/game/[slug]` for module pages (Caddy reserves `/games/<slug>/*`), `/games/social_empires/` launch wiring, cookie/JWKS auth, Guest zero-DB isolation, and all Playwright `data-testid` / ARIA hooks.

## Catalog Source

`portal/src/lib/catalog.ts` remains the single catalog source (`01` `social_empires` playable; `02` `social_wars`, `03` `empires_and_allies`, `04` `farmville_1`, `05` `cityville` in preservation).

## Verification

- `cd portal && npm run typecheck && npm run lint && npm run test && npm run build` (build fetches fonts from Google Fonts via `next/font`; retry if Google returns a transient malformed response).
- `cd portal && npx playwright test` (10/10 pass across `auth-guest.spec.ts`, `isolation.spec.ts`, and `platform-shell.spec.ts`; frozen tests unchanged from `6dc96a0`).
- Implementation commit `6572ccf` (`feat: adopt editorial paper-and-ink portal design with compact hero and collection headings`), coal header/footer chrome commit `1f98d05` (`feat: switch portal header and footer to coal editorial chrome`), verified 2026-12-25.
- **Rendered captures inspected (2026-12-25):** `.impeccable/review/desktop.png` (1440px full page), `.impeccable/review/mobile.png` (390px full page), `brain/screenshots/home-desktop.jpg`, `brain/screenshots/home-titles-menu.jpg`, `brain/screenshots/games-desktop.jpg`, `brain/screenshots/game-social-empires-desktop.jpg`, `brain/screenshots/game-social-wars-desktop.jpg`, `brain/screenshots/home-mobile.jpg`. Home hero H1 renders at 60px / 56px line box on 1440px (`.home-hero` 457px tall, down from 550px), and the catalog `<h2>` “The collection” renders at 34px; header and footer render `#1e1e1d` with `#faf8f3` ink and `#b7b5ae` muted meta; zero horizontal overflow at 1440px and 390px across `/`, `/games`, `/game/social_empires`, `/game/social_wars`, and `/game/nope`.
