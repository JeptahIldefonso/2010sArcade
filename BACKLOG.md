# BACKLOG.md — 2010s Arcade Idea Parking Lot

> Review only between completed slices. Max 1–2 lines per item.

## Game Rollout Queue (After Slice 1D E2E Passes)
- [x] **Social Wars** (`AcidCaos/socialwarriors`) — Containerized, `cloud-save-py` + guest mode (`social_wars`) + R2 redirect wired (Slice 3B); R2 asset upload (470 MB) & live Ruffle `#24594` sprite check pending asset host.
- [x] **Empires & Allies** (`AcidCaos/raisetheempires`) — Containerized (`PORT=5058`), PyAMF/AMF3 + `normalize_ruffle_amf` shim + `cloud-save-py` + guest mode (`empires_and_allies`) + R2 redirect wired (Slice 3C); R2 asset bundle & 9-slice Ruffle `#23681` build pending upload.
- [x] **FarmVille 1** (`AcidCaos/farmvillage`) — Containerized (`PORT=5057`), PyAMF/AMF0-AMF3 + `cloud-save-py` + `migrate_loaded_save` + guest mode (`farmville_1`) + R2 redirect/read-only fallback wired (Slice 3D); 17.81 GiB WARC bundle exceeds R2 10 GB free tier (prune via `scripts/measure_farmville_assets.py` or mount read-only).
- [ ] **CityVille** (`besuper/CityVilleDotnet`) — Separate C#/.NET 11 + EF Core (MS SQL Server -> Postgres) spike; do not use `cityville.ma-gare-mes-trains` live site.

## Unverified Discovery (Clone & Inspect Before Scoping)
- [ ] **ChefVille** (`Natlies/RaiseTheBars`) — Verify public repo access, runtime, save format, and license.
- [ ] **CastleVille** (`Natlies/raidthecastle`) — Verify public repo access, runtime, save format, and license.
- [ ] **Tetris Battle** (`youwayx/tetris-battle`) — Python + Pygame desktop app (not Flash/Ruffle); evaluate Pygbag/WASM or Canvas/JS port separately.

## Platform, Ops & Auth Follow-Ups
- [x] **Automated DB Backups:** Nightly encrypted `pg_dump` via GitHub Actions (Supabase Free has no automatic backups) + 3-day keep-alive ping (Slice 2C).
- [ ] **Facebook OAuth (Deferred):** Requires Meta Business Verification, Privacy Policy, ToS, Data Deletion callback URL, 18–20 working-day review, and manual `linkIdentity()` UI.
- [ ] **Alternative Logins:** Consider Discord OAuth or Email Magic Link in Supabase Auth if users ask for non-Google options.
- [ ] **Desktop Fallback Wrapper:** Only if Slice 0A fails — wrap portal in Electron/Flash launcher (note GPL-3.0 source-disclosure obligation).
- [x] **Player Dashboard & Save Restore UI:** `/account` dashboard with `Last Played` timestamps, server-side `POST /api/saves/[slug]/restore` safety-backup-first restore + `active_lease_id` fencing (Slice 4B).
