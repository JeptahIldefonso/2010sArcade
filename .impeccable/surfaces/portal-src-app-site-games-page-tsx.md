---
version: 1
slug: "portal-src-app-site-games-page-tsx"
primary_target: "portal/src/app/(site)/games/page.tsx"
related_targets:
  - "portal/src/components/CatalogBrowser.tsx"
  - "portal/src/components/GameCard.tsx"
  - "portal/src/lib/catalog.ts"
---

# Surface Brief — Games Catalog (`/games`)

- **Target:** `portal/src/app/(site)/games/page.tsx` + `CatalogBrowser.tsx` + `GameCard.tsx`.
- **Mode:** `experience`
- **Job:** Let visitors search, filter by status (`All`, `Playable now`, `In preservation`), and sort (`Playable first`, `Title A–Z`, `Title Z–A`) every documented game, with live result count, reset action, and clear empty state.
- **Content:** Five cards from `GAME_CATALOG` only. `Social Empires` is playable; the other four are in preservation. Covers are original SVG illustrations at `/games/<slug>/cover.svg`.
- **Contracts:** Unique H1 `Games`; each card is `article.game-card[data-slug][data-status]` with a link to `/game/[slug]`; empty search shows `No games match those filters` and `Clear filters`; `Reset view` appears when filters differ from defaults.
