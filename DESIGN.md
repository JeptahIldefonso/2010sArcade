---
name: 2010s Arcade — Cream Storefront
description: Cream-paper game storefront with dark slate header/footer chrome, amber primary actions, original illustrated game covers, and a top navigation bar with per-game module pages.
world: "cream-storefront"
colors:
  paper-cream: "#f2efe6"
  paper-highlight: "#fbfaf6"
  paper-tint: "#eae6dc"
  ink: "#171c22"
  ink-soft: "#333c46"
  ink-secondary: "#4c565f"
  ink-muted: "#636d77"
  chrome: "#141a22"
  chrome-deep: "#0f141b"
  chrome-panel: "#1b2531"
  chrome-border: "#2b3746"
  chrome-text: "#f7f4ec"
  chrome-muted: "#aeb9c6"
  accent-amber: "#ffb224"
  accent-hover: "#ffc14a"
  accent-ink: "#1c1300"
  success: "#0d5641"
  danger: "#8f241d"
typography:
  display:
    fontFamily: "Barlow Condensed, Arial Narrow, sans-serif"
    fontWeight: 800
    lineHeight: 0.92
  headings:
    fontFamily: "Barlow Condensed, Arial Narrow, sans-serif"
    fontWeight: 700
    lineHeight: 1
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontWeight: 600
    letterSpacing: "0.14em"
    textTransform: uppercase
rounded:
  card: "9px–12px"
  control: "6px"
  badge: "999px"
spacing:
  container: "1320px"
  header-height: "64px"
components:
  header:
    background: "{colors.chrome}"
    height: "64px"
    content: "Brand + Home + Games + Titles menu + Sign in / account"
  guest-strip:
    background: "#fff3d6"
    color: "#4a3712"
    role: "status"
  game-card:
    background: "rgba(251, 250, 246, 0.8)"
    border: "1px solid rgba(23, 28, 34, 0.17)"
    cover: "16:9 original illustration"
  primary-button:
    background: "{colors.accent-amber}"
    color: "{colors.accent-ink}"
    height: "50px"
  game-stage:
    background: "#121922"
    frame: "960 / 640 iframe stage"
---

# Design System: 2010s Arcade — Cream Storefront

## Overview

**Creative North Star: "Cream Paper Shelf, Dark Slate Chrome"**

2010s Arcade is now a straightforward game-platform storefront wrapped around the **existing cream paper background**, which is intentionally unchanged. The page ground remains the original radial paper sheet (`#fbfaf6` → `#f2efe6` → `#eae6dc`) with the subtle multiplicative fiber grain (`opacity: 0.072`). All of the curved-crease concept work is gone: no folding sheet canvas, no bend controls, no sweeping compass arc, no arched plinth cards, and no curved bottom navigation ribbon.

The storefront frame — top navigation bar, persistent Guest caution strip, and footer — is dark slate (`#141a22`) with warm amber (`#ffb224`) primary actions. Main content sits on the cream sheet with dark ink (`#171c22`), flat cards, clear borders, and 16:9 original illustrated covers. Game status is always explicit: **Playable now** for verified Social Empires, **In preservation** for the remaining four documented catalog titles.

## Background Ground Rule

**Do not change the cream page background.** The following ground is preserved from the previous portal implementation:

- `html` / `body` fallback: `background-color: #f2efe6`.
- `.site-shell` ground: `radial-gradient(ellipse 110% 80% at 68% 36%, #fbfaf6 0%, #f2efe6 58%, #eae6dc 100%)`.
- `.paper-fiber-grain`: fixed, non-interactive SVG turbulence grain at `opacity: 0.072`, `mix-blend-mode: multiply`.
- `<meta name="theme-color">` / Next.js `viewport.themeColor`: `#F2EFE6`.

Dark surfaces belong to chrome and game playback only (`.site-header`, `.game-stage`, `.site-footer`), not to the page ground.

## Colors

### Paper (preserved ground)
- **Paper Cream** `#f2efe6` — global page ground and scrollbar track.
- **Paper Highlight** `#fbfaf6` — radial highlight and card/nav surface tint.
- **Paper Tint** `#eae6dc` — outer radial falloff.
- **Ink** `#171c22` — headings, active text, solid active filter chip (14.9:1 on paper).
- **Ink Soft** `#333c46` — lead/body copy (9.74:1 on paper).
- **Ink Secondary** `#4c565f` — secondary descriptions (6.51:1 on paper).
- **Ink Muted** `#636d77` — helper text, placeholders, and meta labels (4.58:1 on `#f2efe6`; 5.05:1 on `#fbfaf6`; meets AA for normal text).

### Slate Chrome
- **Chrome** `#141a22` — header and footer background; `#121922` for the inline game stage.
- **Chrome Panel** `#1b2531` — Titles dropdown and mobile sheet surfaces.
- **Chrome Border** `#2b3746` — hairlines and control outlines.
- **Chrome Text** `#f7f4ec` / `#ffffff` — primary chrome text (15.9:1 on chrome).
- **Chrome Muted** `#aeb9c6` — nav links and secondary chrome copy (8.79:1 on chrome).

### Accent & Status
- **Accent Amber** `#ffb224` with `#1c1300` ink (10.19:1) — `Play as Guest` primary actions, brand mark, active nav underline, Draft kicker labels (`#855608` on paper = 5.48:1).
- **Playable badge** `#0d5641` background, `#f3fff9` text, `#8cf0c5` dot (8.45:1).
- **In preservation badge** `#e9e5da` background, `#46505b` text, `#7d8996` dot (6.52:1).
- **Guest caution strip** `#fff3d6` background, `#4a3712` text, `#e3c280` border (10.31:1).
- **Danger / alert** `#8f241d` on `#fbe6e2`.
- **Focus** `#1f6fb2` on paper; `#8cc8ff` on dark chrome.

## Typography

- **Display & Headings:** `Barlow Condensed` via `next/font/google`, weights 600/700/800, loaded as `--font-display`. Tight, tall shop-poster headlines (`2010s Arcade` hero, game titles, section headings).
- **Body & UI:** `IBM Plex Sans` via `next/font/google`, weights 400/500/600, loaded as `--font-body`. Navigation, buttons, descriptions, metadata, and controls.
- **Labels:** Uppercase IBM Plex Sans 600 with `0.13–0.14em` tracking used sparingly for kickers, footer headings, and table labels.
- **No serif / Didone / STIX / Bodoni anywhere.** Those fonts were removed with the curved-crease world.

## Layout & Routes

- **Container:** `min(1320px, 100%)` with `clamp(1rem, 3vw, 2rem)` horizontal padding.
- **Header (`.site-header`):** Sticky 64px dark bar. Left: brand (`10s` amber mark + `2010s Arcade`). Center-left: `Home`, `Games`, and a `Titles` disclosure listing all five game pages with cover thumbnails and status. Right: signed-out single `Sign in` link to `/#start`; signed-in `Signed in as <email>` + `Logout`. Under 940px, nav collapses into an accessible menu button and `#mobile-nav-panel` sheet with all game links.
- **Guest strip (`.guest-strip`):** Persistent `role="status"` strip directly below the header on every page while signed out. It is the only `role="status"` in the UI and reads exactly: *"Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud."*
- **Inline game stage (`.game-stage`):** When a playable game launches, a dark inline "Now playing" section appears above the page content inside `<main id="main">` and scrolls into view. It carries the title, mode badge (`Guest session — not saved` or `Cloud save session`), optional Guest ID, `Exit game` button, and the `iframe[data-testid="game-frame"]` (`title="2010s Arcade Game"`, width 960, height 640).
- **Routes:**
  - `/` — landing page: hero with `Sign in with Google` / `Play as Guest`, featured Social Empires card, five-game catalog grid, "Two ways to play" save-mode summary, preservation note.
  - `/games` — full catalog with search, status filter chips (`All`, `Playable now`, `In preservation`), sort select (`Playable first`, `Title A–Z`, `Title Z–A`), result count, reset action, and empty-state with `Clear filters`.
  - `/game/[slug]` — module page per game: breadcrumb, 16:9 cover, status badge, title, tagline, genre tags, play/sign-in controls or "Not yet playable" explanation, About/Preservation status panels, and related catalog cards.
  - Unknown `/game/<slug>` → 404 "Game not found" with `Back to all games` link.
- **Why `/game/[slug]`:** `/games/<slug>/*` is reserved by the Caddy reverse proxy for game containers, so module pages must not live under `/games/[slug]`.

## Components

- **`SiteHeader`:** Brand link, semantic `<nav aria-label="Primary">`, `Titles` disclosure (`#titles-menu-panel`, Escape/outside-click close, chevron rotate), account state, mobile menu (`Open menu` / `Close menu`, `#mobile-nav-panel`, closes on navigation).
- **`SiteFooter`:** Conventional multi-column footer (`<footer>` / `contentinfo`) with brand blurb, Platform links, Games list with statuses, catalog count, and legal/illustration disclosure. No ribbon, no arc SVG, no icon-only circular links, no italic colophon.
- **`PortalChrome` + `portal-context.tsx`:** Client shell owning auth state (`initialUserEmail` hydrated from Supabase in `(site)/layout.tsx`), busy state, launch state, Google OAuth, logout, and launch API calls. Renders skip link, header, Guest strip, `role="alert"` error bar, inline stage, and footer.
- **`HomeHero`:** Two-column hero: Draft kicker, `2010s Arcade` H1, lead, actions, platform facts, and featured playable Social Empires cover card.
- **`GameCard`:** `article.game-card` with `data-slug` and `data-status`, full-card link to `/game/[slug]`, 16:9 illustrated cover, absolute status badge, title, two-line tagline, genre tags.
- **`CatalogBrowser`:** Client search/filter/sort over `GAME_CATALOG`; count summary; empty state.
- **`GameModule`:** Module presentation and launch controls. Signed-out playable page offers unique `Play as Guest` and `Sign in with Google` buttons. Signed-in playable page offers `Play Social Empires` and notes cloud saves. Queued titles show "Not yet playable" and no play button or iframe.
- **`GameStage`:** Inline playback panel and iframe stage.
- **Covers:** `portal/public/games/<slug>/cover.svg` — five original vector illustrations (not official key art, not fabricated gameplay screenshots), referenced by `portal/src/lib/catalog.ts`.

## Single Catalog Source

`portal/src/lib/catalog.ts` is the single source for navigation, footer, home page, `/games`, and `/game/[slug]`:

| Slug | Title | Status | Status label |
| --- | --- | --- | --- |
| `social_empires` | Social Empires | `playable` | Playable now |
| `social_wars` | Social Wars | `in_preservation` | In preservation |
| `empires_and_allies` | Empires & Allies | `in_preservation` | In preservation |
| `farmville_1` | FarmVille 1 | `in_preservation` | In preservation |
| `cityville` | CityVille | `in_preservation` | In preservation |

Mockup-only titles (Galaxy Life, Dragon City, Wild Ones, Ninja Saga) and a duplicate "Raise the Empires" entry are excluded. Only Social Empires is marked playable.

## Removed Elements (Do Not Reintroduce)

- `CurvedCreaseShell.tsx` — live folding-sheet canvas, preset pills, `Bend` slider, `Invert` / `Lock` / `Compare` toggles, `Drag disc to bend` helper.
- `CreasePlanDiagram.tsx` — Plan & Section drafting plate.
- `ArcadeIcons.tsx` — curved-world icon set.
- `ArcadeShell.tsx` and old `portal/src/app/page.tsx` — replaced by `PortalChrome`, route-group pages, and `(site)/layout.tsx`.
- Curved bottom navigation ribbon (`viewBox="0 0 520 74"`), circular icon-only footer links, and italic printed colophon.
- CSS/DOM classes: `.curved-footer`, `.curved-nav-ribbon`, `.curved-nav-svg`, `.ribbon-link`, `.footer-colophon`, `.hero-arc-layer`, `.plate-rail`, `.shell-figure`, `.shell-canvas-wrap`, `.shell-controls`, `.shell-states-row`, `.shell-tools-row`, `.arch-btn`, `.plates-band`, `.crease-portal`.
- Typography: `Bodoni_Moda`, `STIX_Two_Text`.
- E2E contract tests now assert none of these curved elements exist in the rendered home page.

## Accessibility

- Semantic landmarks: `header`, `nav[aria-label="Primary"]`, `main#main`, `footer` (`contentinfo`).
- Unique page H1s: `2010s Arcade` on `/`, `Games` on `/games`, game title on module pages, `Game not found` on 404.
- Exact E2E contracts preserved: signed-out unique `Sign in with Google` and `Play as Guest` buttons; `role="status"` Guest caution text; `iframe[data-testid="game-frame"][title="2010s Arcade Game"]` with `/games/social_empires/`; signed-in `Signed in as <email>`, `Play Social Empires`, `Logout`; `role="alert"` for errors.
- Keyboard: disclosure closes on Escape and outside pointer; mobile menu closes on navigation; visible focus outlines (`:focus-visible`); skip link.
- `prefers-reduced-motion` disables smooth scrolling and collapses transitions/animations.
- No horizontal overflow at 390px (verified by Playwright).

## Verification State (2026-12-25)

- Frozen test commit: `6dc96a0` (`test: freeze Night Shelf platform shell, catalog, and game page contracts` — catalog unit tests + `platform-shell.spec.ts`).
- Implementation commit: `8e01928` (`feat: rebuild portal as storefront with top nav, game catalog, and game pages`).
- `npm run typecheck`: pass.
- `npm run lint`: 0 errors, 4 expected `@next/next/no-img-element` warnings (plain `<img>` used intentionally for local SVG covers).
- `npm run test`: 3 files / 17 tests pass.
- `npm run build`: pass (routes `/`, `/games`, `/game/[slug]`, `/api/auth/logout`, `/api/games/[slug]/launch`, `/auth/callback`, `_not-found`).
- `npx playwright test`: 10/10 pass (frozen `auth-guest.spec.ts`, `isolation.spec.ts`, and new `platform-shell.spec.ts`).
- Screenshots captured from the production build: `brain/screenshots/home-desktop.jpg`, `games-desktop.jpg`, `game-social-empires-desktop.jpg`, `game-social-wars-desktop.jpg`, `home-mobile.jpg`.
- `.impeccable/review/desktop.png` and `.impeccable/review/mobile.png` replaced with current home screenshots.

## Do's and Don'ts

### Do
- Keep the existing cream radial background on `.site-shell` and `html`/`body`.
- Use dark slate only for header, footer, and the inline game stage.
- Keep game facts honest: only verified playable titles get a play button and `Playable now`.
- Keep `/game/[slug]` for module pages; never add Next.js routes under `/games/[slug]`.
- Keep cover art original and labeled as illustrations, not gameplay screenshots.

### Don't
- Don't reintroduce curved shell canvases, crease diagrams, curved footer ribbons, circular icon-only nav, or Didone italic styling.
- Don't change the page background color or replace the cream ground with a dark theme.
- Don't mention Facebook OAuth on the portal surface.
- Don't weaken or skip frozen assertions in `auth-guest.spec.ts`, `isolation.spec.ts`, `platform-shell.spec.ts`, or `catalog.test.ts`.
