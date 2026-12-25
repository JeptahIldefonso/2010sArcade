---
version: 1
slug: "portal-src-app-site-games-page-tsx"
primary_target: "portal/src/app/(site)/games/page.tsx"
related_targets:
  - "portal/src/components/CatalogBrowser.tsx"
  - "portal/src/components/GameCard.tsx"
  - "portal/src/components/Icons.tsx"
  - "portal/src/lib/catalog.ts"
  - "portal/src/app/globals.css"
---

# Surface Brief — Games Catalog (`/games`)

- **Target:** `portal/src/app/(site)/games/page.tsx` + `CatalogBrowser.tsx` + `GameCard.tsx`.
- **Mode:** `experience`
- **Pinned World:** `id: paper-folds-pleats-deployable-curved-crease-shell` — Editorial Paper-and-Ink adaptation (cotton-paper ground, 1px charcoal hairlines, `Bodoni Moda` italic headings, `IBM Plex Sans` labels/body, arched-top controls, 2px-corner cards; visual grammar only, zero folding-disc canvas or `Bend`/crease widgets).
- **Visual notes:** The page header pairs a tracked `CATALOG` kicker with the italic serif `Games` H1 at `clamp(2.9rem, 5.2vw, 4.4rem)`. Search, filter chips, and sort controls use hairline borders and solid charcoal active states; catalog cards display plate indexes `01`–`05`, truthful status pills, and circular `↗` arrow badges. Shared full-width coal header (`#1e1e1d`, `#faf8f3` ink, `#b7b5ae` muted nav) and coal archival footer frame the cotton-paper catalog.
- **Job:** Let visitors search, filter by status (`All`, `Playable now`, `In preservation`), and sort (`Playable first`, `Title A–Z`, `Title Z–A`) every documented game, with live result count, reset action, and clear empty state.
- **Content:** Five cards from `GAME_CATALOG` only. `Social Empires` is playable; the other four are in preservation. Covers are original SVG illustrations at `/games/<slug>/cover.svg`.
- **Contracts:** Unique H1 `Games`; each card is `article.game-card[data-slug][data-status]` with a link to `/game/[slug]`; empty search shows `No games match those filters` and `Clear filters`; `Reset view` appears when filters differ from defaults.
