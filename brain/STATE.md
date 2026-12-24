# STATE.md — 2010s Arcade Ground Truth (ADR-Lite)

## Current Slice
- **Active Slice:** **Slice 1 Complete (1A–1D verified)** — Ready for Slice 2 (production Caddy/TLS + Cloudflare R2 asset upload + live Supabase E2E).
- **Completed Slices:** **Slice 0A (Tier 0 Dual-Protocol Spike)**, **Slice 1A** (SQL schema + RLS + `cloud-save-py` JWKS), **Slice 1B** (Next.js portal + Google OAuth + Guest banner + Caddy proxy + sliding cookie), **Slice 1C** (`social_empires` multi-user + ephemeral guest refactor + LRU write-behind cache + `active_lease_id` fencing + read-only container root), **Slice 1D** (Playwright E2E 2-account isolation + guest zero-DB + stale-tab `409` fencing).
- **Next Slices (Atomic):** Deploy / R2 offload / live Supabase OAuth + PostgreSQL smoke check, then `empires_and_allies` (PyAMF/AMF3).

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
