---
version: 2
slug: "portal-src-app-page-tsx"
primary_target: "portal/src/app/(site)/page.tsx"
related_targets:
  - "portal/src/app/(site)/layout.tsx"
  - "portal/src/app/(site)/games/page.tsx"
  - "portal/src/app/(site)/game/[slug]/page.tsx"
  - "portal/src/components/PortalChrome.tsx"
  - "portal/src/components/SiteHeader.tsx"
  - "portal/src/components/SiteFooter.tsx"
  - "portal/src/components/HomeHero.tsx"
  - "portal/src/components/GameCard.tsx"
  - "portal/src/components/CatalogBrowser.tsx"
  - "portal/src/components/GameModule.tsx"
  - "portal/src/components/GameStage.tsx"
  - "portal/src/lib/catalog.ts"
---

# Surface Brief — 2010s Arcade Storefront (`/`, `/games`, `/game/[slug]`)

- **Target:** `portal/src/app/(site)/` route group with shared `PortalChrome`, `SiteHeader`, `SiteFooter`, and `portal/src/app/globals.css`. Replaces the removed `portal/src/app/page.tsx` + `ArcadeShell.tsx` + curved-crease components.
- **Mode:** `experience`
- **Audience:** Players revisiting classic 2010s Flash games (`Social Empires` first) in a modern browser without plugins, choosing instant ephemeral Guest Play or persistent Google Account cloud saves.
- **Job:** Present 2010s Arcade as a trustworthy game storefront: real top navigation, clear playable versus in-preservation status, independent module page per title, one-action Guest or Google launch for the verified playable title, and unmistakable Guest non-persistence warning.
- **Proof:** Live same-origin game launch (`POST /api/games/social_empires/launch`), persistent Guest caution `role="status"` strip, factual catalog (`social_empires` playable; `social_wars`, `empires_and_allies`, `farmville_1`, `cityville` in preservation), original 16:9 illustrated covers disclosed as illustrations.
- **Constraints:** Preserve every Playwright E2E selector and `AGENTS.md` invariant: `2010s Arcade` `<h1>`, unique `Sign in with Google` and `Play as Guest` buttons, exactly one `role="status"` with the exact Guest caution copy, `iframe[data-testid="game-frame"]` targeting `/games/social_empires/`, zero `/facebook/i` mentions, `role="alert"` errors, `prefers-reduced-motion`, AA contrast. Keep the existing cream paper background; remove all curved shell/ribbon markup and CSS.

## Direction contract

- **THESIS:** A clean, dark-chrome game storefront set on the preserved cream paper background. Chrome (top navbar, persistent Guest strip, conventional footer) frames a cream catalog; each game gets a real module page instead of one monolithic wall of decorative plates. Every trace of the curved-crease shell and curved bottom ribbon is gone.
- **OWN-WORLD:** `Cream Storefront` — preserved cream radial paper ground (`#fbfaf6` → `#f2efe6` → `#eae6dc`), subtle paper fiber grain, slate chrome (`#141a22`, `#121922` stage, `#1b2531` panels), amber accent (`#ffb224` / `#1c1300`), Barlow Condensed display, IBM Plex Sans body/UI, flat bordered cards, 16:9 original vector covers, status badges (`Playable now` green, `In preservation` neutral).
- **STORY:** A visitor lands on `/`, sees the real top navbar and clear choice (`Play as Guest` or `Sign in with Google`), browses five honest game cards, optionally opens `/games` to filter/search/sort, opens any game's module page at `/game/[slug]`, and launches Social Empires as Guest into an inline dark stage while the Guest caution strip remains visible. Queued titles explain preservation status with no play button.
- **FIRST VIEWPORT:** Sticky dark 64px header with `10s 2010s Arcade` brand, `Home`, `Games`, `Titles` disclosure, and single `Sign in` link; amber-tinted Guest caution strip directly below; cream hero with `FLASH-ERA WORLDS, BACK IN THE BROWSER` kicker, monumental `2010s Arcade`, lead, amber `Play as Guest`, paper/white `Sign in with Google`, platform facts, and featured Social Empires cover card.
- **FORM:** `seededFrom: cream-paper-slate-storefront`. User directives: remove the curved-crease shell and curved ribbon footer completely; keep the current background color unchanged; build a real top navbar and a module page per game with truthful playable status.
- **FINISH:** Verified with frozen catalog unit tests and `platform-shell.spec.ts`, existing `auth-guest.spec.ts` and `isolation.spec.ts` unchanged and passing; refreshed `DESIGN.md`, `PRODUCT.md`, `.impeccable/design.json`, `.impeccable/review/*.png`, and `brain/screenshots/*.jpg`.
