---
version: 1
slug: "portal-src-app-site-game-slug-page-tsx"
primary_target: "portal/src/app/(site)/game/[slug]/page.tsx"
related_targets:
  - "portal/src/components/GameModule.tsx"
  - "portal/src/components/GameStage.tsx"
  - "portal/src/app/(site)/not-found.tsx"
  - "portal/src/lib/catalog.ts"
---

# Surface Brief — Game Module Page (`/game/[slug]`)

- **Target:** `portal/src/app/(site)/game/[slug]/page.tsx` + `GameModule.tsx` + `(site)/not-found.tsx`.
- **Mode:** `experience`
- **Job:** Give every documented game its own storefront module page: breadcrumb, 16:9 illustrated cover, status badge, H1 title, tagline, genre tags, primary action area, About panel, Preservation status table, and related catalog cards.
- **States:**
  - **Playable + signed out:** unique `Play as Guest` button and `Sign in with Google` button; Guest launch mounts the inline dark `GameStage` iframe (`/games/social_empires/`).
  - **Playable + signed in:** `Play Social Empires` cloud-save launch action.
  - **In preservation:** `Not yet playable` box, no play button and no iframe.
  - **Unknown slug:** `notFound()` → 404 `Game not found` heading and `Back to all games` link.
- **Routing constraint:** Module pages live at `/game/[slug]`, never `/games/[slug]`, because Caddy routes `/games/<slug>/*` to game containers.
