# Production Deployment Runbook — 2010s Arcade

Concise runbook for running and operating **2010s Arcade** behind Caddy (`docker-compose.prod.yml`) on a single origin.

## 1. Architecture & Same-Origin Routing

All browser traffic terminates at Caddy so the `arcade_session` cookie (`HttpOnly; SameSite=Lax; Secure; Path=/`) stays strictly same-origin:

| Path | Upstream | Notes |
| --- | --- | --- |
| `/` and `/api/*`, `/auth/callback` | `portal:3000` | Next.js standalone server (`output: "standalone"`) |
| `/games/social_empires` | — | `308` permanent redirect to `/games/social_empires/` |
| `/games/social_empires/*` | `social-empires:5055` | Prefix stripped via `handle_path`; `gunicorn --workers 1 --threads 8` |

Security invariants enforced by `docker-compose.prod.yml`:
- `portal` and `social-empires` run as non-root users with `read_only: true`, `tmpfs: [/tmp]`, `no-new-privileges:true`, and `cap_drop: [ALL]`.
- `caddy` waits for both `portal` and `social-empires` healthchecks to report `healthy` before starting.
- `caddy` healthcheck probes Caddy's localhost admin endpoint (`http://127.0.0.1:2019/config/`), which works identically across `:80`, `localhost`, and production HTTPS modes.

## 2. Environment Variables

Copy `.env.example` to `.env` on the production host (never commit `.env`).

| Variable | Consumed by | Notes |
| --- | --- | --- |
| `APP_DOMAIN` | `caddy` | `:80` (local HTTP), `localhost` (internal HTTPS), or `arcade.example.com` (Let's Encrypt HTTPS) |
| `NEXT_PUBLIC_SUPABASE_URL` | `portal` (build + runtime) | `https://<YOUR_PROJECT_REF>.supabase.co` — also used to derive `<url>/auth/v1/.well-known/jwks.json` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | `portal` (build + runtime) | Supabase publishable/anon key |
| `SUPABASE_JWKS_URL` | Reference / `cloud-save-py` tooling | `https://<YOUR_PROJECT_REF>.supabase.co/auth/v1/.well-known/jwks.json` (not required by `portal` container directly) |
| `DATABASE_URL` | `social-empires` | Supabase transaction pooler URI (port `6543`, `?sslmode=require`) |
| `APP_SECRET_KEY` | `portal` + `social-empires` | **Must match exactly** across both services; 64 hex chars (256-bit) |
| `STATIC_ASSETS_BASE_URL` | `social-empires` (optional) | Empty = serve Flash assets read-only from container image; set to R2/CDN base URL to offload |
| `RUFFLE_JS_URL` | `social-empires` (optional) | Defaults to `https://unpkg.com/@ruffle-rs/ruffle/ruffle.js` |
| `GAME_VERSION` | `social-empires` (optional) | Defaults to `SocialEmpires0926bsec.swf` |
| `SAVE_FLUSH_INTERVAL_SECONDS` | `social-empires` (optional) | Defaults to `30` (write-behind flush interval) |
| `GUEST_SESSION_TTL_SECONDS` | `social-empires` (optional) | Defaults to `1800` |
| `SAVE_CACHE_MAX_USERS` | `social-empires` (optional) | Defaults to `256` |

> **Note:** `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` are baked into the Next.js client bundle at Docker build time (`portal/Dockerfile` `ARG`s). Changing either requires rebuilding `portal`.

## 3. DNS, Domain & TLS (`APP_DOMAIN`)

1. Point DNS records for your chosen domain (e.g. `APP_DOMAIN=arcade.example.com`) to the Docker host's public IP:
   - `A` record: `arcade.example.com` → `<HOST_IPV4>`
   - `AAAA` record (if IPv6 enabled): `arcade.example.com` → `<HOST_IPV6>`
   - Keep DNS proxy/orange-cloud **off** initially if you want Caddy to complete standard Let's Encrypt ACME HTTP-01/TLS-ALPN-01 issuance directly (or configure Cloudflare Full (Strict) TLS after cert issuance).
2. Open inbound firewall ports on the host:
   - `80/tcp` (ACME HTTP-01 challenge + HTTP→HTTPS redirect)
   - `443/tcp` (HTTPS)
   - `443/udp` (HTTP/3 QUIC)
3. Set `APP_DOMAIN=arcade.example.com` in `.env`. Caddy automatically obtains and renews Let's Encrypt certificates stored in the `caddy_data` volume.
   - For local HTTPS testing with self-signed TLS, use `APP_DOMAIN=localhost`.
   - For plain HTTP smoke tests only, leave `APP_DOMAIN=:80` (note the `Secure` cookie caveat in Section 6).

## 4. Supabase Auth URL Configuration

In the Supabase Dashboard → **Authentication → URL Configuration**:

- **Site URL:**
  - Production: `https://<APP_DOMAIN>` (e.g. `https://arcade.example.com`)
- **Redirect URLs** (add one per line):
  - `https://<APP_DOMAIN>/auth/callback`
  - `http://localhost:3000/auth/callback` (local `next dev` / Playwright)
  - `https://localhost/auth/callback` (optional local Caddy HTTPS rehearsal)

Confirm `portal/src/components/PortalChrome.tsx` matches this path (`redirectTo: ${window.location.origin}/auth/callback`).

## 5. Google Cloud OAuth Setup

In Google Cloud Console → **APIs & Services → Credentials → OAuth 2.0 Client ID (Web application)**:

- **Authorized JavaScript origins:**
  - `https://<APP_DOMAIN>` (e.g. `https://arcade.example.com`)
  - `http://localhost:3000` (local development)
  - `https://localhost` (optional local Caddy HTTPS rehearsal)
- **Authorized redirect URIs:**
  - `https://<YOUR_PROJECT_REF>.supabase.co/auth/v1/callback`

Paste the Google **Client ID** and **Client Secret** into Supabase Dashboard → **Authentication → Providers → Google** and save. Do **not** place the Google Client Secret in `.env`, `portal`, or `social-empires`.

## 6. Production Rehearsal & Verification Checklist

Run on a host with Docker Compose v2 and a populated `.env` (including game assets in `games/social_empires/assets/` unless `STATIC_ASSETS_BASE_URL` is configured):

```bash
# 1. Validate merged compose config (exit 0, no YAML/interpolation errors)
docker compose -f docker-compose.prod.yml config

# 2. Build and start stack
docker compose -f docker-compose.prod.yml up --build -d

# 3. Confirm all three services reach healthy state: caddy, portal, social-empires
docker compose -f docker-compose.prod.yml ps
```

Verify same-origin routing (use `APP_DOMAIN=localhost` with `curl -k` so `Secure` cookies round-trip automatically over HTTPS; on plain `http://` `:80`, `curl` will **not** resend a `Secure` cookie unless passed manually via `-H "Cookie: ..."`):

```bash
ORIGIN="https://localhost"   # or "https://<APP_DOMAIN>"

# 1. Portal root renders HTTP 200 without missing-auth-config banner
BODY=$(curl -skS -w "\n%{http_code}" "${ORIGIN}/")
echo "$BODY" | tail -n 1 | grep -qx "200"
! echo "$BODY" | grep -q "Server auth configuration missing"

# 2. Guest launch returns HTTP 200, sets arcade_session cookie, and returns launchUrl
LAUNCH=$(curl -skS -c /tmp/arcade.cookies -i \
  -X POST "${ORIGIN}/api/games/social_empires/launch" \
  -H "Content-Type: application/json" \
  -d '{"mode":"guest"}')
echo "$LAUNCH" | grep -q "200"
echo "$LAUNCH" | grep -iq "^set-cookie: arcade_session=.*HttpOnly.*SameSite=Lax.*Secure"
echo "$LAUNCH" | grep -q '"/games/social_empires/"'

# 3. Game route via Caddy on the exact same origin returns HTTP 200 with cookie
curl -skS -b /tmp/arcade.cookies -o /dev/null -w "%{http_code}\n" "${ORIGIN}/games/social_empires/"
# Expect: 200 (and 401 without the cookie, confirming zero-trust enforcement)

# 4. Trailing-slash redirect check
curl -skS -o /dev/null -w "%{http_code} %{redirect_url}\n" "${ORIGIN}/games/social_empires"
# Expect: 308 -> ${ORIGIN}/games/social_empires/

rm -f /tmp/arcade.cookies
```

Also verify unauthenticated direct health checks inside the compose network:

```bash
docker compose -f docker-compose.prod.yml exec -T caddy wget -qO- http://127.0.0.1:2019/config/ >/dev/null && echo "caddy healthy"
docker compose -f docker-compose.prod.yml exec -T social-empires python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:5055/healthz').read().decode())"
```

## 7. Secret Rotation Runbook

Generate a new 256-bit `APP_SECRET_KEY` with:

```bash
node -e "console.log(require('crypto').randomBytes(32).toString('hex'))"
```

| Secret | Where stored | Rotation steps | Downtime / user impact |
| --- | --- | --- | --- |
| `DATABASE_URL` | Host `.env` → `social-empires` | 1. Reset DB password in Supabase **Project Settings → Database**. 2. Update `DATABASE_URL` in `.env` (keep transaction pooler host/port `6543` and `?sslmode=require`). 3. Run `docker compose -f docker-compose.prod.yml up -d social-empires` (triggers graceful `SIGTERM` flush first). 4. Check `social-empires` logs for DB connect errors and verify `healthz`. | Brief restart (~5–15s); queued LRU saves flush on `SIGTERM` before exit. |
| `SUPABASE_SECRET_KEY` | Host `.env` / admin tooling only (not passed into `portal` or `social-empires` containers) | 1. Create a new secret key in Supabase **Project Settings → API Keys**. 2. Update `.env` and any CI/admin scripts that use it. 3. Verify admin tooling works, then revoke the old key in Supabase. | Zero downtime for `portal` and `social-empires`. |
| Google `Client Secret` | Google Cloud Console + Supabase Auth provider config (not in app `.env`) | 1. In Google Cloud **OAuth 2.0 Client**, add a new secret (Google allows two active secrets during cutover). 2. Paste the new secret into Supabase **Authentication → Providers → Google** and save. 3. Run a test Google sign-in on `https://<APP_DOMAIN>`. 4. Delete/disable the old secret in Google Cloud. | Zero downtime when using dual-secret overlap. |
| `APP_SECRET_KEY` | Host `.env` → `portal` **and** `social-empires` (must match) | 1. Generate a new 64-hex key. 2. Update `APP_SECRET_KEY` in `.env`. 3. Recreate **both** services together: `docker compose -f docker-compose.prod.yml up -d --force-recreate portal social-empires`. 4. Confirm both return healthy and test a fresh guest launch + `/games/social_empires/`. | Immediately invalidates all existing `arcade_session` cookies; players simply click **Play** again (Google Supabase auth sessions remain intact). |

> **Hygiene note:** Keep `.env` free of duplicate keys (last entry wins in dotenv parsers). Only store runtime keys needed by `docker-compose.prod.yml` on the production host.

## 8. Cloudflare R2 Static Asset Offload (`STATIC_ASSETS_BASE_URL`)

When ready to move large Flash SWFs/sprites (e.g. `social_empires` ~1.25 GB, `social_wars` 470 MB+, `farmville_1` ~17 GB WARC) off game containers to Cloudflare R2 (zero egress):

1. **Create an R2 bucket & public custom domain** (e.g. `https://assets.example.com`). Objects live under `<game_slug>/<path>` (e.g. `social_empires/swf/SocialEmpires0926bsec.swf`).
2. **Apply the required R2 CORS policy** (allows Ruffle/browser `GET`/`HEAD` requests from `APP_DOMAIN`):
   ```bash
   python scripts/upload_r2_assets.py --print-cors-policy --app-domain "${APP_DOMAIN}"
   ```
   Paste the printed JSON into **Cloudflare Dashboard → R2 → `<bucket>` → Settings → CORS Policy**:
   ```json
   [
     {
       "AllowedOrigins": ["https://arcade.example.com"],
       "AllowedMethods": ["GET", "HEAD"],
       "AllowedHeaders": ["*"],
       "ExposeHeaders": ["ETag", "Content-Length", "Content-Type"],
       "MaxAgeSeconds": 86400
     }
   ]
   ```
3. **Pre-extract, deduplicate, and upload** with `scripts/upload_r2_assets.py` (stdlib-only AWS SigV4, never scrapes CDNs at runtime). Required env vars:
   - `R2_ACCOUNT_ID`
   - `R2_ACCESS_KEY_ID`
   - `R2_SECRET_ACCESS_KEY`
   - `R2_BUCKET`

   ```bash
   # Preview plan & write SHA-256 deduplication manifest (zero network calls)
   python scripts/upload_r2_assets.py \
     --game-slug social_empires \
     --source games/social_empires/assets \
     --dedup-manifest /tmp/social_empires.manifest.json \
     --dry-run

   # Upload to R2 (skips unchanged objects; sets Cache-Control per extension)
   python scripts/upload_r2_assets.py \
     --game-slug social_empires \
     --source games/social_empires/assets \
     --skip-existing \
     --workers 8
   ```
   - Static SWFs, sprites, images, audio, fonts, and binaries receive `Cache-Control: public, max-age=31536000, immutable`.
   - XML/JSON/text configs receive `Cache-Control: public, max-age=3600`.
   - Default `--dedup-mode manifest` keeps every logical path under `<game_slug>/` (zero 404s for duplicate aliases) while recording duplicate SHA-256 groups in the manifest; `--dedup-mode content` uploads unique blobs only.
4. **Configure `STATIC_ASSETS_BASE_URL`** in `.env` (no trailing slash):
   ```dotenv
   STATIC_ASSETS_BASE_URL=https://assets.example.com
   ```
   `games/social_empires/server.py` routes both `static_assets_loader` and all 3 legacy compatibility SWF aliases (`05122012_projectiles.swf`, `05122012_magicParticles.swf`, `05122012_dynamic.swf`) through `build_static_asset_url()` / `_serve_static_asset()`:
   - When `STATIC_ASSETS_BASE_URL` is set → HTTP `302` redirect to `${STATIC_ASSETS_BASE_URL}/social_empires/<path>`.
   - When unset/blank → read-only local fallback from `ASSETS_DIR` (`404` if missing).
5. **Apply & verify:**
   ```bash
   docker compose -f docker-compose.prod.yml up -d social-empires
   curl -I "https://<APP_DOMAIN>/games/social_empires/default01.static.socialpointgames.com/static/socialempires/swf/SocialEmpires0926bsec.swf"
   ```
   Expect `302` with `Location: https://assets.example.com/social_empires/swf/SocialEmpires0926bsec.swf`.
6. **Rollback:** Clear `STATIC_ASSETS_BASE_URL=` in `.env`, ensure `games/social_empires/assets/` is present in the image (unignored in root `.dockerignore`), and recreate `social-empires`.

## 9. Restore from Encrypted Backup

GitHub Actions runs two zero-cost ops workflows (configure secrets under **Repo Settings → Secrets and variables → Actions**):

| Secret | Used by | Notes |
| --- | --- | --- |
| `DATABASE_URL` | `db-backup.yml`, `supabase-keepalive.yml` | Use Supabase **Session Pooler** URI (`port 5432`, `?sslmode=require`, IPv4-compatible) — avoid transaction pooler (`6543`) for `pg_dump` and direct IPv6-only hosts on GitHub runners. |
| `BACKUP_PASSPHRASE` | `db-backup.yml` | High-entropy passphrase stored in your password manager (not in the repo or `.env`). |

- **Backups (`.github/workflows/db-backup.yml`):** Runs daily at `03:23 UTC` (plus manual `workflow_dispatch`), streams `pg_dump --format=custom --schema=public --no-owner` directly into `gpg --symmetric --cipher-algo AES256` (no plaintext dump ever touches runner disk), and uploads `arcade-db-<timestamp>.dump.gpg` as a GitHub Actions artifact retained for **14 days**.
- **Keep-alive (`.github/workflows/supabase-keepalive.yml`):** Runs every 3 days (`06:17 UTC`) and executes a read-only `SELECT 1;` so Supabase Free does not auto-pause after 7 days of inactivity.

### Restore Procedure

1. Open the **Nightly Encrypted DB Backup** workflow run in GitHub Actions, download the `arcade-db-backup-<timestamp>` artifact zip, and extract `arcade-db-<timestamp>.dump.gpg`.
2. Decrypt locally into a temporary directory (keep permissions restrictive and delete the plaintext `.dump` when finished):
   ```bash
   umask 077
   gpg --decrypt --output arcade-db.dump arcade-db-<timestamp>.dump.gpg
   ```
   You will be prompted for `BACKUP_PASSPHRASE`.
3. Restore into the target Supabase database using `pg_restore` (PostgreSQL 17 client) against a port `5432` connection URI (Session Pooler or Direct Connection if IPv6 is available):
   ```bash
   pg_restore \
     --clean \
     --if-exists \
     --no-owner \
     --dbname "postgresql://postgres.<REF>:<PASSWORD>@<HOST>:5432/postgres?sslmode=require" \
     arcade-db.dump
   ```
   > **Note:** Dumps cover `--schema=public` only (leaving Supabase-managed `auth`, `storage`, and `realtime` schemas untouched). If restoring to a brand-new Supabase project rather than the same one, the referenced `auth.users(id)` UUIDs must already exist before FK constraints on `user_profiles`, `game_saves`, and `game_save_backups` can succeed.
4. Confirm RLS and grants are intact after restore (ACLs are preserved in the dump since `--no-acl` is omitted):
   ```bash
   psql "$DATABASE_URL" -c "\dp public.*" -c "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname = 'public';"
   ```
   Expect `rowsecurity = t` on all 3 tables and `SELECT` granted only to `authenticated` (no `anon` access or browser writes). If needed, re-apply the `REVOKE`/`GRANT` statements from `supabase/migrations/20261225000000_init_arcade_schema.sql`.
5. Delete the decrypted dump file immediately:
   ```bash
   rm -f arcade-db.dump
   ```

## 10. Operational Notes & Troubleshooting

- **Single worker requirement:** Keep `gunicorn --workers 1 --threads 8` on `social-empires` so the in-memory per-user LRU write-behind cache and `active_lease_id` lock remain coherent inside one process.
- **No disk writes:** `social-empires` and `portal` enforce `read_only: true` with `tmpfs: /tmp`. Any runtime write outside `/tmp` will fail with `EROFS`.
- **Supabase Free Tier pause:** Mitigated by `.github/workflows/supabase-keepalive.yml` (`SELECT 1;` every 3 days). If a project still pauses (e.g. disabled workflow or expired DB password), wake it in the Supabase Dashboard before launching.
- **Stale assets / env:** Rebuild `portal` (`--build`) whenever changing `NEXT_PUBLIC_SUPABASE_URL` or `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
