# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary users are players revisiting classic 2010s Flash social and strategy games (starting with Social Empires) in a modern desktop or mobile browser without installing Flash Player or desktop wrappers. They arrive wanting to jump straight into a preserved game as a Guest or sign in with Google to keep their town/save across reloads and devices.

## Product Purpose

**2010s Arcade** is a public web preservation portal deployed on Vercel that runs classic 2010s Flash games via self-hosted WebAssembly Ruffle inside a same-origin reverse proxy, offering zero-friction ephemeral **Guest Play** and persistent **Google Account** cloud saves backed by Supabase PostgreSQL.

## Positioning

Unlike single-user local Flash emulators or desktop wrappers, 2010s Arcade preserves multi-user Flash game backends in isolated containers with asymmetric JWKS verification, same-origin sliding `HttpOnly; SameSite=Lax; Secure` game session cookies, per-user LRU write-behind caching, and `active_lease_id` stale-tab fencing — while letting anyone play immediately as a strictly in-memory Guest with zero database writes. The portal itself is presented as a clear game storefront: a real top navigation bar, an honest preservation catalog, and a dedicated module page for every game.

## Operating Context

- **Browser runtime:** Modern web browsers running WebAssembly Ruffle inside an iframe routed at `/games/<slug>/` behind a same-origin reverse proxy (`/` → Next.js portal, `/games/<slug>/*` → game containers).
- **Portal routes:**
  - `/` — landing/intro page with hero actions, featured playable game, full catalog grid, and save-mode explanation.
  - `/games` — searchable, filterable, sortable catalog of all documented titles.
  - `/game/[slug]` — dedicated module page per game (must not be `/games/[slug]` because Caddy reserves `/games/<slug>/*` for game containers).
  - Unknown `/game/<slug>` — 404 with link back to all games.
- **Primary live title:** `social_empires` (Social Empires, JSON POST backend) — the only title marked **Playable now**.
- **Catalog in preservation:** `social_wars` (Social Wars), `empires_and_allies` (Empires & Allies), `farmville_1` (FarmVille 1), `cityville` (CityVille) — all marked **In preservation**, with no play button.
- **Deferred / not in catalog:** Facebook OAuth (`BACKLOG.md`); mockup-only titles Galaxy Life, Dragon City, Wild Ones, Ninja Saga; duplicate "Raise the Empires" entry. ChefVille and CastleVille remain unverified backlog discoveries.
- **Devices:** Desktop-first for the 960×640 Flash stage, with responsive top navigation/mobile menu at ≤940px and verified zero horizontal overflow at 390×844.

## Capabilities and Constraints

- **Two play modes (binding):**
  - **Guest Play (`mode: "guest"`):** Ephemeral in-memory starter state (`guest_<random_id>`), zero PostgreSQL reads/writes, TTL-evicted. Must ALWAYS display the exact persistent caution notice when not signed in: *"Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud."* Rendered once per page in a `role="status"` strip below the header.
  - **Google Account (`mode: "user"`):** Supabase Auth Google OAuth unlocking persistent cloud saves via `/api/games/social_empires/launch` and `/auth/callback`. No Facebook OAuth (deferred to `BACKLOG.md` — zero Facebook mentions on the page).
- **Verified E2E contracts (must remain intact):**
  - Accessible heading: `2010s Arcade` on `/`
  - Unique signed-out buttons: `Sign in with Google`, `Play as Guest`
  - Signed-in controls: `Play Social Empires`, `Logout`, identity display `Signed in as <email>`
  - Single `role="status"` Guest caution banner (`data-testid="guest-caution-banner"`) carrying the exact Guest caution text
  - Game iframe (`iframe[data-testid="game-frame"]`, `title="2010s Arcade Game"`) targeting `/games/social_empires/` after launch on `/` or `/game/social_empires`
  - Error surface (`role="alert"`) and Guest session identifier when active
  - Top navigation (`nav[aria-label="Primary"]`), `Titles` menu (`#titles-menu-panel`), mobile menu (`Open menu`, `#mobile-nav-panel`), real `contentinfo` footer, catalog filters/search/sort, queued game `Not yet playable` state, and 404 `Game not found`
  - No curved shell, curved ribbon, `.shell-canvas-wrap`, `.plate-rail`, or `.curved-footer` elements rendered
- **Security invariants:** Zero raw client `user_id` trust, no JWTs in FlashVars/query strings, no direct browser database writes, no container disk writes.

## Brand Commitments

- **Name:** `2010s Arcade`
- **Voice:** Calm, exact, factual about save state and playable status. Never invent testimonials, user counts, uptime claims, or unverified games as playable. Never fabricate gameplay screenshots.
- **Pinned Aesthetic World:** **Cream Storefront** — the existing cream paper/sheet background is preserved unchanged, framed by dark slate header/footer chrome, warm amber primary actions, Barlow Condensed + IBM Plex Sans, flat bordered cards, and original illustrated 16:9 covers. All curved-crease shell and curved-ribbon concepts are removed.

## Evidence on Hand

- Frozen unit tests: `portal/tests/unit/catalog.test.ts`; catalog implementation in `portal/src/lib/catalog.ts`.
- Existing verified backend/E2E suite: `portal/tests/e2e/auth-guest.spec.ts` and `portal/tests/e2e/isolation.spec.ts` (Slice 1A–1D complete).
- Storefront shell E2E suite: `portal/tests/e2e/platform-shell.spec.ts` — committed before implementation as `6dc96a0`, passing after implementation commit `8e01928`.
- Original illustrated covers committed in `portal/public/games/<slug>/cover.svg` for all five catalog entries; disclosed in the footer as illustrations, not in-game screenshots.
- Current rendered evidence: `brain/screenshots/*.jpg`; `.impeccable/review/desktop.png` and `.impeccable/review/mobile.png` updated to the current home page.
- Design system ground truth: `DESIGN.md`; state record: `brain/STATE.md`.

## Product Principles

1. **Preservation truth over hype:** Clearly distinguish the playable title (`Social Empires`) from queued titles; never imply an in-preservation game can launch.
2. **Function first and intact:** Flash launch, Guest/Google modes, zero-DB Guest isolation, and frozen E2E selectors must keep working before any visual polish.
3. **Keep the existing cream background:** The user explicitly asked to preserve the current background; adapt surfaces, typography, and contrast around it rather than switching to a dark page ground.
4. **Real platform navigation:** Top nav and footer use real text links and a per-game route, never curved decorative ribbons or icon-only navigation.

## Accessibility & Inclusion

- Semantic landmarks, unique H1s per route, keyboard-focusable disclosure/menu controls, Escape and outside-click handling, visible focus rings, skip link.
- WCAG AA contrast: body ink on cream ≥ 9.7:1; muted ink `#636d77` ≥ 4.58:1 on `#f2efe6` and ≥ 5.05:1 on `#fbfaf6`; chrome text ≥ 8.7:1; amber buttons 10.19:1.
- `role="status"` live region for the Guest caution strip; `role="alert"` for errors; `prefers-reduced-motion` respected.
