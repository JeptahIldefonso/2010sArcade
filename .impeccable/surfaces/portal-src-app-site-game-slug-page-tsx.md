---
version: 1
slug: "portal-src-app-site-game-slug-page-tsx"
primary_target: "portal/src/app/(site)/game/[slug]/page.tsx"
related_targets:
  - "portal/src/components/GameModule.tsx"
  - "portal/src/components/GameStage.tsx"
  - "portal/src/components/GameCard.tsx"
  - "portal/src/app/(site)/not-found.tsx"
  - "portal/src/lib/catalog.ts"
  - "portal/src/app/globals.css"
---

# Surface Brief — Game Module Page (`/game/[slug]`)

- **Target:** `portal/src/app/(site)/game/[slug]/page.tsx` + `GameModule.tsx` + `(site)/not-found.tsx`.
- **Mode:** `experience`
- **Pinned World:** `id: paper-folds-pleats-deployable-curved-crease-shell` — Editorial Paper-and-Ink adaptation (cotton-paper ground, 1px charcoal hairlines, `Bodoni Moda` italic headings, `IBM Plex Sans` labels/body, arched-top controls, 2px-corner cards; visual grammar only, zero folding-disc canvas or `Bend`/crease widgets).
- **Visual notes:** The module hero pairs the uncropped 16:9 cover with breadcrumb, status badge, italic serif game title (`clamp(2.85rem, 5vw, 4.4rem)`), tagline, genre tags, and arched action area; the inline Ruffle `GameStage` is the deepest dark region (`#161615` ground, `#f5f3ed` ink, mono Guest ID), framed by the shared coal header (`#1e1e1d`, `#faf8f3` ink) and coal archival footer on the cotton-paper body.
- **Job:** Give every documented game its own storefront module page: breadcrumb, 16:9 illustrated cover, status badge, H1 title, tagline, genre tags, primary action area, About panel, Preservation status table, and related catalog cards.
- **States:**
  - **Playable + signed out:** unique `Play as Guest` button and `Sign in with Google` button; Guest launch mounts the inline dark `GameStage` iframe (`/games/social_empires/`).
  - **Playable + signed in:** `Play Social Empires` cloud-save launch action.
  - **In preservation:** `Not yet playable` box, no play button and no iframe.
  - **Unknown slug:** `notFound()` → 404 `Game not found` heading and `Back to all games` link.
- **Routing constraint:** Module pages live at `/game/[slug]`, never `/games/[slug]`, because Caddy routes `/games/<slug>/*` to game containers.
