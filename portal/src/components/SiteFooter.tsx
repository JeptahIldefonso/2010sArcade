import Link from "next/link";
import { GAME_CATALOG, PLAYABLE_SLUGS } from "@/lib/catalog";

export function SiteFooter() {
  const preservationCount = GAME_CATALOG.length - PLAYABLE_SLUGS.length;

  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-top">
          <div className="footer-brand">
            <Link href="/" className="footer-brand-link">
              <span className="brand-mark" aria-hidden="true">
                10s
              </span>
              <span className="footer-brand-name">2010s Arcade</span>
            </Link>
            <p className="footer-blurb">
              A public preservation portal for classic 2010s Flash games, running in the browser
              on WebAssembly Ruffle with same-origin cloud saves.
            </p>
          </div>

          <nav className="footer-col" aria-label="Platform">
            <p className="footer-heading">Platform</p>
            <Link href="/" className="footer-link">
              Home
            </Link>
            <Link href="/games" className="footer-link">
              All games
            </Link>
            <Link href="/account" className="footer-link">
              Account &amp; saves
            </Link>
          </nav>

          <nav className="footer-col footer-col--games" aria-label="Games">
            <p className="footer-heading">Games</p>
            {GAME_CATALOG.map((game) => (
              <Link key={game.slug} href={`/game/${game.slug}`} className="footer-link footer-game-link">
                <span>{game.title}</span>
                <span className={`footer-game-status footer-game-status--${game.status}`}>
                  {game.statusLabel}
                </span>
              </Link>
            ))}
          </nav>
        </div>

        <div className="footer-bottom">
          <p className="footer-count">
            {PLAYABLE_SLUGS.length} playable now <span aria-hidden="true">·</span> {preservationCount} in
            preservation
          </p>
          <p className="footer-legal">
            2010s Arcade is an independent preservation project. Original game names and artwork
            belong to their respective owners. Archive covers are original illustrations, not
            in-game screenshots.
          </p>
        </div>
      </div>
    </footer>
  );
}
