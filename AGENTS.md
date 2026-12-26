# AGENTS.md — 2010s Arcade Constitution

## 1. Project & Tech Stack
- **Name & Goal:** **2010s Arcade** — Public web portal for classic 2010s Flash preservation games deployed on Railway behind single-origin Caddy (`https://arcade2010s.up.railway.app`), supporting **Google Account** cloud saves and **Guest Play** (no login required, unsaved).
- **Frontend:** Next.js (App Router, TypeScript) + Ruffle WebAssembly Flash emulator.
- **Gateway & Assets:** Same-origin reverse proxy (Caddy on Railway / Docker Compose) routing `/` -> Next.js portal and `/games/<slug>/*` -> game containers; static SWFs/sprites offloaded to private Backblaze B2 via an edge-cached Cloudflare Worker proxy (`STATIC_ASSETS_BASE_URL`).
- **Auth & DB:** Supabase Auth (Google OAuth + asymmetric JWKS) + Supabase PostgreSQL (`user_profiles`, `game_saves`, `game_save_backups`).
- **Game Backends:** Heterogeneous Dockerized preservation servers (Python/Flask + potential .NET/C# for CityVille); Python servers share `packages/cloud-save-py`.

## 2. Hard Invariants ("NEVER DO X")
- **Function Before Form:** NEVER style or polish UI before core runtime behavior (Flash load, Guest/Google modes, DB save/load, E2E isolation) is verified.
- **Zero Trust & Same-Origin Auth:** NEVER trust a raw browser `user_id`, NEVER pass JWTs in FlashVars/query strings, and NEVER use symmetric HS256 secrets. Verify Supabase asymmetric JWKS once at launch and mint a sliding, same-origin `HttpOnly; SameSite=Lax; Secure` game cookie signed with a 256-bit `APP_SECRET_KEY`.
- **Guest Mode Isolation:** NEVER write Guest Play (`guest_<random_id>`) data to PostgreSQL or disk. Guest sessions run strictly in-memory with a starter state and MUST display a persistent caution banner: *"Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud."*
- **Strict RLS:** NEVER leave `public` tables open. Enable Supabase RLS on all tables; allow `SELECT` only for `auth.uid() = user_id` and deny all direct browser writes.
- **No Container Disk Writes:** NEVER write player saves or dynamically scraped CDN assets to container disk. Use PostgreSQL + per-user LRU write-behind caching (30–60s flush) and pre-extracted Cloudflare R2 assets.
- **No Global Save Preloading:** NEVER call single-user `load_saved_villages()` startup/request loaders against PostgreSQL.
- **No Scope Creep:** NEVER add unplanned features mid-slice. Park ideas in `BACKLOG.md` (1–2 lines) and continue.
- **No Test Cheating:** NEVER weaken, skip, or delete frozen failing assertions. Commit frozen tests (`test:`) before implementation on Tiers 2–3.
- **Plan Defects:** If a plan/spec is broken (e.g., Ruffle AMF failure, missing column), STOP immediately, amend `.brain/STATE.md`, and wait for approval.

## 3. Execution Tiers & Workflow
- **Tier 0 (Exploratory Spike):** Local feasibility test only. No TDD, no UI polish, no diff audit. Record go/no-go in `.brain/STATE.md` and discard spike code.
- **Tier 1 (Tiny Fix):** 1-message plan -> minimal edit -> verify CLI -> commit.
- **Tier 2 (Feature Slice):** Read-only atomic plan (5–15 lines) -> commit frozen failing tests (`test:`) -> bare functional skeleton -> E2E smoke test -> verify & commit.
- **Tier 3 (Core Arch / Auth / Migrations / Security):** All Tier 2 steps + fresh-session Cross-Model Adversarial Diff Audit (`git diff <test-commit>..HEAD`) + real-browser smoke check.

## 4. 3-Strike Stop Rule (Token Protection)
- If the same build, lint, or test error fails **3 times in a row**, STOP immediately. Summarize the error, what was tried, and wait for human direction.

## 5. Mandatory Verification Commands
```bash
# Frontend (portal/)
cd portal && npm run typecheck && npm run lint && npm run test && npm run build
cd portal && npx playwright test

# Python Save Adapter & Game Backends (packages/cloud-save-py/)
cd packages/cloud-save-py && ruff check . && mypy . && pytest

# Database & Containers
supabase db reset
docker compose config