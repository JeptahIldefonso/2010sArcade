# 2010s Arcade

[![CI](https://github.com/JeptahIldefonso/2010sArcade/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JeptahIldefonso/2010sArcade/actions/workflows/ci.yml)

**A calm, editorial web portal for preserving and playing classic 2010s Flash games.**

2010s Arcade pairs a warm cotton-paper Next.js storefront with self-hosted game backends, Ruffle WebAssembly emulation, and optional Google cloud saves. **Guest Play** needs no account, runs in memory only, and never writes to PostgreSQL or disk. The catalog is deliberately honest: a game is marked playable only when it actually boots and saves correctly.

<img src="brain/screenshots/home-desktop.jpg" alt="2010s Arcade home page with coal header and footer, compact editorial hero, and catalog section" width="720" />

## Catalog status

| Game | Route | Status |
| --- | --- | --- |
| **Social Empires** | `/game/social_empires` | **Playable now** — Guest Play + Google cloud saves |
| **Social Wars** | `/game/social_wars` | In preservation — not yet playable |
| **Empires & Allies** | `/game/empires_and_allies` | In preservation — not yet playable |
| **FarmVille 1** | `/game/farmville_1` | In preservation — not yet playable |
| **CityVille** | `/game/cityville` | In preservation — not yet playable |

Browse and filter the full catalog at `/games`; visit `/` for the home page and featured game.

## Architecture

```text
Browser
   │  same-origin cookies only (HttpOnly; SameSite=Lax; Secure)
   ▼
Caddy gateway (proxy/Caddyfile)
   ├── /                          ──▶ Next.js portal (portal/)          :3000
   └── /games/social_empires/*    ──▶ Flask game backend (:5055)
                                          ├── Supabase Auth (Google OAuth + JWKS)
                                          └── Supabase PostgreSQL (RLS + pooled saves)
```

- The portal and game backend share one origin through the gateway, so game cookies stay same-origin.
- Supabase JWTs are verified asymmetrically (RS256/ES256) against JWKS; raw browser `user_id` values are never trusted.
- Player saves live in PostgreSQL through `packages/cloud-save-py` with per-user leases and checkpoints.
- Static Flash assets are served from Cloudflare R2 (or a supplied base URL); no player saves or scraped assets are written to container disk.

## Repository layout

```text
portal/                        Next.js 15 App Router portal (TypeScript, Vitest, Playwright)
packages/cloud-save-py/        Shared Python JWKS verifier + PostgreSQL save adapter
games/                         Dockerized preservation backends
supabase/                      Schema migration with RLS policies + RLS test script
proxy/                         Caddy same-origin gateway configuration
docs/                          Design system, product brief, and deployment runbook
brain/, .impeccable/           Decision log, review captures, surface briefs
BACKLOG.md, AGENTS.md          Parked ideas and engineering constitution
```

## Tech stack

- **Frontend:** Next.js 15 (App Router), React 19, TypeScript, custom CSS design system, Ruffle WebAssembly
- **Backend:** Python 3.11, Flask, gunicorn, psycopg 3
- **Auth & data:** Supabase Auth (Google OAuth + asymmetric JWKS) and Supabase PostgreSQL with row-level security
- **Gateway:** Caddy
- **Testing:** Vitest, Playwright, pytest, Ruff, mypy

## Getting started

### Prerequisites

- Node.js 22+ and npm
- Python 3.10+ (3.11 recommended)
- Optional: Docker Desktop/Engine, Supabase CLI

### 1. Run the portal

```bash
cd portal
cp .env.example .env.local
npm ci
npm run dev
```

Open `http://localhost:3000`.

| Variable | Required | Notes |
| --- | --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | For Google sign-in and cloud saves | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | For Google sign-in and cloud saves | Supabase anon/publishable key |
| `APP_SECRET_KEY` | For signed game cookies | 64 hex chars (32 bytes) |

Generate a secret with:

```bash
node -e "console.log(require('crypto').randomBytes(32).toString('hex'))"
```

The storefront and catalog render without Supabase credentials; Google sign-in and cloud saves require a configured Supabase project, and minting game launch cookies requires a valid `APP_SECRET_KEY`. Add `http://localhost:3000/auth/callback` (plus your production origin) to Supabase Auth redirect URLs for Google OAuth.

### 2. Apply the database schema

```bash
supabase start
supabase db reset
```

`supabase/migrations/20261225000000_init_arcade_schema.sql` creates `user_profiles`, `game_saves`, and `game_save_backups` with RLS enabled. `supabase/tests/rls_test.sql` verifies the access rules.

### 3. Set up the Python save adapter

```bash
cd packages/cloud-save-py
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
source .venv/bin/activate
pip install -e ".[dev]"
```

Run its checks:

```bash
ruff check . && mypy . && pytest
```

The Playwright isolation suite also needs the backend's light dependencies inside that same virtualenv:

```bash
pip install -r ../../games/social_empires/requirements.txt
```

### 4. Run the Playwright suite

```bash
cd portal
npx playwright install chromium
npm run build
npx playwright test
```

Playwright starts `npm run start` automatically. `portal/tests/e2e/isolation.spec.ts` spawns `portal/tests/e2e/se_e2e_server.py` using the repo virtualenv (`.venv/bin/python` on Linux/macOS, `.venv/Scripts/python.exe` on Windows). Set `E2E_PYTHON` to point at a specific interpreter. The E2E harness swaps PostgreSQL for an in-memory store and stubs game-data config, so it runs on a clean checkout without the game asset bundle.

### 5. Optional: run the full stack with Docker

```bash
docker compose config
docker compose up --build
```

> **Game runtime assets are not redistributed in this repository.** `games/social_empires/` contains source code only; large Flash game assets, configs, and downloaded bundles (`assets/`, `config/`, `distr/`, `mods/`, `stub/`, `tools/`, extra `villages/`, and the standalone upstream templates) are excluded by `.gitignore`. To run full gameplay locally, supply the runtime data from the upstream [Social Emperors project](https://github.com/AcidCaos/socialemperors) into `games/social_empires/`, or set `STATIC_ASSETS_BASE_URL` to an asset host. The portal, unit tests, and automated E2E tests run without the asset bundle.

## Verification

| Scope | Command |
| --- | --- |
| Portal typecheck, lint, unit tests, build | `cd portal && npm run typecheck && npm run lint && npm run test && npm run build` |
| Portal E2E (10 tests) | `cd portal && npx playwright test` |
| Python save adapter | `cd packages/cloud-save-py && ruff check . && mypy . && pytest` |
| Social Empires backend tests (optional; needs local runtime config) | `pytest games/social_empires/tests` (with the repo virtualenv active) |

The portal, save adapter, and Playwright checks run on every push and pull request via [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Security model

- **Zero-trust auth:** Never trust a raw browser `user_id`; verify Supabase JWTs with asymmetric JWKS and mint a sliding same-origin `HttpOnly; SameSite=Lax; Secure` `arcade_session` cookie signed with a 256-bit `APP_SECRET_KEY`.
- **Guest isolation:** Guest sessions (`guest_<random_id>`) are strictly in-memory with a starter state, show a persistent caution banner, and never touch PostgreSQL or disk.
- **Strict RLS:** All `public` tables have RLS enabled; `SELECT` is limited to `auth.uid() = user_id` and direct browser writes are denied.
- **No container disk saves:** Saves use PostgreSQL plus per-user LRU write-behind caching; static assets are pre-extracted to R2.
- **No secrets in git:** Real environment files (`.env`, `.env.*`) are ignored; only `.env.example` is tracked.

## Design & project docs

- [`docs/DESIGN.md`](docs/DESIGN.md) — Editorial paper-and-ink design system, tokens, and components
- [`docs/PRODUCT.md`](docs/PRODUCT.md) — Product brief, brand commitments, and accessibility targets
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Production deployment runbook
- [`brain/STATE.md`](brain/STATE.md) — Current delivery state and evidence
- [`BACKLOG.md`](BACKLOG.md) — Parked ideas and the game rollout queue
- [`AGENTS.md`](AGENTS.md) — Engineering constitution and verification tiers
- [`.impeccable/`](.impeccable/) — Surface briefs and review captures

## Credits & license

- **Social Empires backend:** Adapted from the [Social Emperors preservation project](https://github.com/AcidCaos/socialemperors) by The Social Emperors team, licensed under **GPL-3.0**. See [`games/social_empires/LICENSE`](games/social_empires/LICENSE).
- **Flash emulation:** [Ruffle](https://ruffle.rs/) (open-source Flash Player emulator written in Rust, compiled to WebAssembly).
- **Original portal & save adapter:** © 2026 Jeptah Ildefonso. The five catalog covers in `portal/public/games/*/cover.svg` are original illustrations, not in-game screenshots.
