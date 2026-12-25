# STATE.md — 2010s Arcade Ground Truth (ADR-Lite)

## Current Slice
- **Active Slice:** **Slice 1 Complete (1A–1D verified)** — Ready for Slice 2 (production Caddy/TLS + Cloudflare R2 asset upload + live Supabase E2E).
- **Completed Slices:** **Slice 0A (Tier 0 Dual-Protocol Spike)**, **Slice 1A** (SQL schema + RLS + `cloud-save-py` JWKS), **Slice 1B** (Next.js portal + Google OAuth + Guest banner + Caddy proxy + sliding cookie), **Slice 1C** (`social_empires` multi-user + ephemeral guest refactor + LRU write-behind cache + `active_lease_id` fencing + read-only container root), **Slice 1D** (Playwright E2E 2-account isolation + guest zero-DB + stale-tab `409` fencing).
- **Next Slices (Atomic):** Deploy / R2 offload / live Supabase OAuth + PostgreSQL smoke check, then `empires_and_allies` (PyAMF/AMF3).

## Portal Storefront Redesign (2026-12-25, verified)

- **Status:** Complete. Curved-crease shell and curved navigation ribbon fully removed; portal rebuilt as a cream-paper game storefront with a real top navbar and per-game module pages.
- **Commits:** Frozen tests `6dc96a0` (`test: freeze Night Shelf platform shell, catalog, and game page contracts`) → implementation `8e01928` (`feat: rebuild portal as storefront with top nav, game catalog, and game pages`).
- **Background (must not change):** User required keeping the current background. `html`/`body` remain `#f2efe6`; `.site-shell` keeps `radial-gradient(ellipse 110% 80% at 68% 36%, #fbfaf6 0%, #f2efe6 58%, #eae6dc 100%)` plus `.paper-fiber-grain` (`opacity: 0.072`, multiply). Dark chrome is limited to header, inline game stage, and footer/panels.
- **Visual world:** "Cream Storefront" — `Barlow Condensed` display/headings + `IBM Plex Sans` body/UI; amber `#ffb224` primary action with `#1c1300` ink; slate `#141a22` header/footer; flat bordered cards on cream. Full tokens and rules in `DESIGN.md`.
- **Routes:** `/` landing (hero with `Play as Guest` / `Sign in with Google`, featured Social Empires, 5-card catalog grid, save-mode section), `/games` catalog with search/status filters/sort/reset/empty state, `/game/[slug]` per-game module page (breadcrumb, cover, status, controls or "Not yet playable", About + Preservation status, related games), unknown slugs render 404 (`Game not found` + `Back to all games`). Module pages intentionally live at `/game/[slug]` because Caddy reserves `/games/<slug>/*`.
- **Catalog source:** `portal/src/lib/catalog.ts` (`GAME_CATALOG`, `PLAYABLE_SLUGS`, `getGameBySlug`). Five documented titles: `social_empires` (**Playable now**), `social_wars`, `empires_and_allies`, `farmville_1`, `cityville` (all **In preservation**). Mockup-only titles and duplicate "Raise the Empires" excluded.
- **Components:** `(site)/layout.tsx` (server Supabase email lookup + `force-dynamic`), `PortalChrome.tsx` + `portal-context.tsx` (auth/busy/error/launch state, skip link, single persistent Guest `role="status"` strip, `role="alert"` error bar, inline stage), `SiteHeader.tsx` (Primary nav, Titles disclosure `#titles-menu-panel`, account controls, mobile `#mobile-nav-panel`), `SiteFooter.tsx` (conventional multi-column footer), `HomeHero.tsx`, `GameCard.tsx`, `CatalogBrowser.tsx`, `GameModule.tsx`, `GameStage.tsx`, `Icons.tsx`. Original vector covers at `portal/public/games/<slug>/cover.svg`.
- **Removed elements:** `CurvedCreaseShell.tsx` (canvas, preset pills, Bend slider, Invert/Lock/Compare, "Drag disc to bend"), `CreasePlanDiagram.tsx`, `ArcadeIcons.tsx`, `ArcadeShell.tsx`, old `portal/src/app/page.tsx`; curved ribbon footer SVG (`viewBox="0 0 520 74"`), circular icon-only footer links, italic colophon; CSS/DOM `.curved-footer`, `.curved-nav-ribbon`, `.curved-nav-svg`, `.ribbon-link`, `.footer-colophon`, `.hero-arc-layer`, `.plate-rail`, `.shell-figure`, `.shell-canvas-wrap`, `.shell-controls`, `.shell-states-row`, `.shell-tools-row`, `.arch-btn`, `.plates-band`, `.crease-portal`; fonts `Bodoni_Moda` / `STIX_Two_Text`.
- **Evidence / screenshots:** `brain/screenshots/home-desktop.jpg`, `games-desktop.jpg`, `game-social-empires-desktop.jpg`, `game-social-wars-desktop.jpg`, `home-mobile.jpg`; `.impeccable/review/desktop.png` and `.impeccable/review/mobile.png` refreshed; `DESIGN.md`, `PRODUCT.md`, `BACKLOG.md`, `.impeccable/design.json`, and `.impeccable/surfaces/portal-src-app-page-tsx.md` updated.
- **Verification:** `npm run typecheck` pass; `npm run lint` 0 errors / 4 `no-img-element` warnings; `npm run test` 3 files / 17 tests pass; `npm run build` pass; `npx playwright test` 10/10 pass (frozen `auth-guest.spec.ts` + `isolation.spec.ts` unchanged, new `platform-shell.spec.ts` green). Note: kill stale `next start` processes and remove `.next` before rebuilding after moving routes, otherwise old chunks can be served.

## Slice 0A Findings (2026-12-25, Ruffle `0.9.0-nightly.2026.12.24`)
- **Decision Locked:** **Web Ruffle** (self-hosted nightly) + Python `normalize_ruffle_amf` shim for PyAMF backends.
- **`social_empires` (`AcidCaos/socialemperors`, JSON POST):**
  - **Initial load:** PASS (0 console errors, `command.php` 200 OK).
  - **Actions:** 3/10 (dismissed intro, selected Town Hall, trained Villager: Food `700->650`, XP `4->9`, Pop `6->7`). Blocked at tutorial step 2/7 ("Select the villager") due to a sprite click/hit-test issue under Ruffle — re-check in Slice 1C.
  - **Reload:** PASS (server state persisted cleanly).
  - **Upstream bugs caught:** `fx/p.miniFireball2.swf` returned 4x HTTP 500 (`urllib.request` not imported in `urlretrieve` fallback; lines 153/157 also miss `f` prefix). `templates/ruffle.html` line 116 has malformed `friendsInfo` flashvar (missing `=`, extra `}`).
- **`empires_and_allies` (`AcidCaos/raisetheempires`, PyAMF/AMF3):**
  - **AMF wire check (`#24697` / `#22965` CONFIRMED LIVE):** Ruffle nightly still sends `header_hex: 0000` (`amf_version: 0`) and AS3 Arrays as int-keyed `pyamf.MixedArray` dicts across all 6 captured gateway requests.
  - **Initial load & reload:** PASS with upstream `normalize_ruffle_amf` shim (`0` console errors, `0` failed requests, `gateway.php` 200 OK, full island rendered). Mid-tutorial Barracks placement was not yet flushed before reload.
  - **Actions:** 10/10 attempted (Build Barracks `5000->4800` coins, energy `25->23`, XP `0->2`, advanced through framing stage).
  - **Env notes:** Upstream `templates/ruffle.html` has `LogLevel` typo (should be `logLevel`); `libscrc==1.8.1` has no Windows wheel past Python 3.10 (`cp310`); missing `instance/` dir crashes SQLite startup.

## Locked Architectural Decisions
- **Product & Deployment:** Public web portal named **2010s Arcade**, deployed on **Vercel**.
- **Runtime:** **Web Ruffle** (nightly, self-hosted) + Python `normalize_ruffle_amf` shim for AMF backends.
- **Two Play Modes:**
  - **Guest Play (No Login):** Ephemeral in-memory starter state (`guest_<random_id>`, zero PostgreSQL reads/writes, TTL-evicted) + persistent UI caution banner warning progress is not saved without Google login.
  - **Google Account (Cloud Saves):** Supabase Google OAuth unlocks persistent saves in PostgreSQL. Facebook OAuth deferred to `BACKLOG.md`.
- **3-Table Schema:**
  - `user_profiles(user_id UUID PK, legacy_uid BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE)` — starts at `10,000,000` (31-bit safe).
  - `game_saves(user_id UUID, game_slug TEXT, save_data JSONB, active_lease_id UUID, updated_at TIMESTAMPTZ, PK(user_id, game_slug))`.
  - `game_save_backups(id BIGINT PK, user_id UUID, game_slug TEXT, save_data JSONB, created_at TIMESTAMPTZ)` — session start or 15-min checkpoints only.
- **Auth & Session Flow:** Verify Supabase asymmetric JWKS (`/.well-known/jwks.json`) once at launch -> mint sliding `HttpOnly; SameSite=Lax; Secure` game cookie behind a same-origin reverse proxy.
- **Concurrency & Egress Control:** Separate tab-lease fencing (`active_lease_id`) from per-user command locking inside an in-memory LRU write-behind cache (flushed every 30–60s + shutdown).
- **Static Assets:** Pre-extract SWFs/sprites to Cloudflare R2 (10 GB free, $0 egress); strip runtime `urlretrieve` CDN scraping.

## Rejected Alternatives (Do Not Re-Suggest)
- **No Desktop Wrapper (Electron/Flash):** Unnecessary after Slice 0A Web Ruffle GO (revisit only if Ruffle hits a hard blocker later).
- **No Render Free Tier for Multi-Game:** 750 shared hrs/month suspends 7 services in 4.5 days + 5 GB bandwidth cap + ephemeral disk.
- **No `crossdomain.xml` for Ruffle:** Ignored by WebAssembly Ruffle; use same-origin proxy + `upgradeToHttps: true`.
- **No Per-Write `session_version` CAS:** Drops legitimate overlapping single-tab Flash requests. Use `active_lease_id` + per-user lock.
- **No `PROMT.md` in Repo:** Retired to eliminate spec drift.

## Active Risks & Known Quirks
- **Ruffle AMF (`#24697`, `#22965`):** Confirmed active in `0.9.0-nightly.2026.12.24`; mitigated by `normalize_ruffle_amf` shim.
- **Ruffle Hit-Testing (SE tutorial step 2/7):** Newly trained villager could not be selected under tutorial spotlight; re-test on non-tutorial village in Slice 1C.
- **Take-Two IP / DMCA:** Hosting copyrighted `.swf`/sprite assets carries DMCA risk on Vercel/Cloudflare/GitHub.
- **Free-Tier Idle Policies:** Supabase Free pauses after 7 days idle with no auto-backups; Oracle Always Free reclaims idle VMs.
