# STATE.md — 2010s Arcade Ground Truth (ADR-Lite)

## Current Slice
- **Active Slice:** **Slice 1 Complete (1A–1D verified)** — Ready for Slice 2 (production Caddy/TLS + Cloudflare R2 asset upload + live Supabase E2E).
- **Completed Slices:** **Slice 0A** (Dual-Protocol Spike), **Slice 1A** (SQL schema + RLS + `cloud-save-py` JWKS), **Slice 1B** (Next.js portal + Google OAuth + Guest banner + Caddy proxy + sliding cookie), **Slice 1C** (`social_empires` multi-user + ephemeral guest + LRU write-behind + `active_lease_id` fencing + read-only root), **Slice 1D** (Playwright E2E 2-account isolation + guest zero-DB + stale-tab `409` fencing).
- **Next Slices:** Deploy / R2 offload / live Supabase OAuth + PostgreSQL smoke check, then `empires_and_allies` (PyAMF/AMF3).

## Locked UI Design System (2026-12-25, verified)
- **Visual System:** User-pinned `id: paper-folds-pleats-deployable-curved-crease-shell` (**Editorial Adaptation** — monochrome cotton-paper & charcoal-ink visual grammar only). Replaces dark slate bar & bright yellow button chrome.
- **Palette & Material:** Cotton paper body ground (`#f4f2ec` / `#fbfaf6` → `#e8e4da` radial sheet + multiplicative grain `0.068`), soft black ink (`#141413`), charcoal primary `#1e1e1d`, muted graphite `#4e4d49` / `#5c5b56` (AA ≥ 5.5:1), 1px charcoal hairlines, subtle graphite offset shadows. Coal chrome (`#1e1e1d` full-bleed bars with `#faf8f3` ink and `#b7b5ae` meta) frames the sticky top header and archival footer, matching the `Play as Guest` button; `#161615` remains the inline Ruffle game stage (`.game-stage`).
- **Typography:** `Bodoni Moda` italic (display, headings, card titles, arched button labels, plate numerals) + `IBM Plex Sans` (body prose, tracked uppercase nav/micro-labels, inputs) + `ui-monospace` (Guest ID only).
- **Signature Controls:** Full-width coal sticky header (`#1e1e1d`, `#faf8f3` brand/active nav, `#b7b5ae` resting nav, `HOME`/`GAMES`/`TITLES ▾` paper-bright dropdown with plate indexes `01`–`05`, paper-bright circular-arrow `Sign in` pill); arched-top charcoal primary / hairline paper secondary buttons; crisp `2px`-corner game cards with uncropped 16:9 covers, floating status pills, plate indexing, and circular `↗` arrow badges; single faint non-interactive `.hero-compass-line` SVG arc; full-width coal 3-column footer (`#1e1e1d`, `#faf8f3` italic links, `#b7b5ae` meta, translucent cream hairlines).
- **Hard Exclusions Enforced:** Zero 3D/2D folding disc, zero canvas mesh/physics widget, zero `Bend` slider or state toggles, zero `Invert/Lock/Compare` buttons, zero `Plan & Section` diagrams, zero curved bottom dock, zero banned legacy class names/text.
- **Layout & Security Preserved:** Existing routes (`/`, `/games`, `/game/[slug]`, 404), `/games/social_empires/` launch wiring, cookie/JWKS auth, Guest zero-DB isolation, exact `role="status"` Guest caution banner (`data-testid="guest-caution-banner"`), and all Playwright hooks intact.
- **Compact Hero & Collection Heading (2026-12-25 refinement):** Home hero H1 reduced to `clamp(2.55rem, 4.3vw, 3.75rem)` (60px at 1440px, ~41px mobile) with tighter padding, `1.16fr/0.84fr` columns (gap max `3.7rem`), and compact featured-card body so `.home-hero` measures 457px tall (was 550px); home catalog H2 copy changed from “Browse the catalog” to **“The collection”** with `.section-title` reduced to `clamp(1.7rem, 2.5vw, 2.15rem)` (34px at 1440px) and `.section-index` at `1rem`.
- **Coal Chrome Refinement (2026-12-25):** Top sticky header and archival footer switched from cotton paper to `#1e1e1d` coal matching the `Play as Guest` button: header uses `#faf8f3` cream brand/active nav and `#b7b5ae` muted links with a paper-bright `Sign in` pill; footer uses `#faf8f3` italic links, `#b7b5ae` headings/statuses/blurb/legal, `#f5f3ed` count, and translucent cream hairlines; focus rings on coal use `#f5f3ed`; dropdown/mobile panels stay paper-bright with ink text. Contrast 15.72:1 (cream on coal) and 8.13:1 (muted meta on coal); zero horizontal overflow at 1440px/390px across `/`, `/games`, both game modules, and 404.
- **Docs & Evidence:** Implementation commits `6572ccf` (editorial redesign) and `1f98d05` (coal header/footer chrome); `DESIGN.md`, `PRODUCT.md`, `.impeccable/design.json`, `.impeccable/surfaces/portal-src-app-page-tsx.md`, `.impeccable/review/{desktop,mobile}.png`, and `brain/screenshots/{home-desktop,home-titles-menu,games-desktop,game-social-empires-desktop,game-social-wars-desktop,home-mobile}.jpg`.

## Portal Architecture & Catalog
- **Routes:** `/` (hero + featured Social Empires + 5-card catalog + save modes), `/games` (search, status filters, sort, empty state), `/game/[slug]` (module page; `/games/<slug>/*` reserved by Caddy), unknown slug → 404 (`Game not found`).
- **Catalog (`portal/src/lib/catalog.ts`):** `01` `social_empires` (**Playable now**); `02` `social_wars`, `03` `empires_and_allies`, `04` `farmville_1`, `05` `cityville` (**In preservation**).
- **Components:** `(site)/layout.tsx`, `PortalChrome.tsx`, `portal-context.tsx`, `SiteHeader.tsx`, `SiteFooter.tsx`, `HomeHero.tsx`, `GameCard.tsx`, `CatalogBrowser.tsx`, `GameModule.tsx`, `GameStage.tsx`, `Icons.tsx`.
- **Quirk:** Kill stale `next start` processes and remove `.next` before rebuilding if port 3000 is occupied, otherwise Playwright reuses old chunks without test env vars.

## Slice 0A Findings (2026-12-25, Ruffle `0.9.0-nightly.2026.12.24`)
- **Decision Locked:** **Web Ruffle** (self-hosted nightly) + Python `normalize_ruffle_amf` shim for PyAMF backends.
- **`social_empires` (JSON POST):** Initial load PASS (`0` console errors, `command.php` 200 OK); 3/10 actions (blocked at tutorial step 2/7 sprite hit-test under Ruffle); reload PASS.
- **`empires_and_allies` (PyAMF/AMF3):** AMF wire bugs `#24697` / `#22965` confirmed live; mitigated by `normalize_ruffle_amf` shim (`0` console errors, `gateway.php` 200 OK, 10/10 tutorial build actions attempted).

## Locked Architectural Decisions
- **Deployment & Runtime:** Public web portal **2010s Arcade** on **Vercel**, Web Ruffle nightly (self-hosted), same-origin reverse proxy.
- **Two Play Modes:** Guest Play (`guest_<random_id>`, strictly in-memory, zero DB writes, persistent caution banner) and Google Account cloud saves (Supabase OAuth + PostgreSQL; Facebook OAuth deferred to `BACKLOG.md`).
- **3-Table Schema:** `user_profiles(user_id UUID PK, legacy_uid BIGINT IDENTITY UNIQUE starting 10,000,000)`, `game_saves(user_id, game_slug, save_data JSONB, active_lease_id UUID, updated_at TIMESTAMPTZ)`, `game_save_backups(id, user_id, game_slug, save_data, created_at)`.
- **Auth & Concurrency:** Supabase asymmetric JWKS verified once at launch → sliding `HttpOnly; SameSite=Lax; Secure` cookie; `active_lease_id` fencing + per-user lock inside LRU write-behind cache (30–60s flush).
- **Static Assets:** Pre-extract SWFs/sprites to Cloudflare R2 (10 GB free, $0 egress); strip runtime `urlretrieve` CDN scraping.

## Rejected Alternatives (Do Not Re-Suggest)
- No Desktop Wrapper (Electron/Flash); No Render Free Tier for multi-game; No `crossdomain.xml` for Ruffle; No per-write `session_version` CAS; No `PROMT.md` in repo.

## Active Risks & Known Quirks
- **Ruffle AMF (`#24697`, `#22965`):** Mitigated by `normalize_ruffle_amf` shim.
- **Ruffle Hit-Testing (SE tutorial step 2/7):** Re-test on non-tutorial village in Slice 1C/2.
- **Take-Two IP / DMCA:** Copyrighted `.swf`/sprite hosting risk.
- **Free-Tier Idle Policies:** Supabase Free pauses after 7 days idle; Oracle Always Free reclaims idle VMs.
