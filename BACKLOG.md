# BACKLOG.md — 2010s Arcade Idea Parking Lot

> Review only between completed slices. Max 1–2 lines per item.

## Game Rollout Queue (After Slice 1D E2E Passes)
- [ ] **Social Wars** (`AcidCaos/socialwarriors`) — Containerize, offload 470 MB assets to R2, wire `cloud-save-py` + guest mode (`social_wars`), check Ruffle sprite bug `#24594`.
- [ ] **Empires & Allies** (`AcidCaos/raisetheempires`) — Audit SQLite/SQLAlchemy `models.py` for PostgreSQL migration + Ruffle AMF0 shim (`empires_and_allies`).
- [ ] **FarmVille 1** (`AcidCaos/farmvillage`) — Measure deduplicated assets from ~17 GB WARC archive for R2 + wire `cloud-save-py` (`farmville_1`).
- [ ] **CityVille** (`besuper/CityVilleDotnet`) — Separate C#/.NET 11 + EF Core (MS SQL Server -> Postgres) spike; do not use `cityville.ma-gare-mes-trains` live site.

## Unverified Discovery (Clone & Inspect Before Scoping)
- [ ] **ChefVille** (`Natlies/RaiseTheBars`) — Verify public repo access, runtime, save format, and license.
- [ ] **CastleVille** (`Natlies/raidthecastle`) — Verify public repo access, runtime, save format, and license.

## Platform, Ops & Auth Follow-Ups
- [ ] **Automated DB Backups:** Nightly encrypted `pg_dump` via GitHub Actions (Supabase Free has no automatic backups).
- [ ] **Facebook OAuth (Deferred):** Requires Meta Business Verification, Privacy Policy, ToS, Data Deletion callback URL, 18–20 working-day review, and manual `linkIdentity()` UI.
- [ ] **Alternative Logins:** Consider Discord OAuth or Email Magic Link in Supabase Auth if users ask for non-Google options.
- [ ] **Desktop Fallback Wrapper:** Only if Slice 0A fails — wrap portal in Electron/Flash launcher (note GPL-3.0 source-disclosure obligation).
- [ ] **Player Dashboard & Save Restore UI:** "Last Played" timestamps, player dashboard, and `game_save_backups` 1-click restore UI (after Slice 2 live deploy).