import Link from "next/link";
import { GAME_CATALOG, PLAYABLE_SLUGS } from "@/lib/catalog";
import { HomeHero } from "@/components/HomeHero";
import { GameCard } from "@/components/GameCard";
import { ArrowRightIcon, CloudIcon, LeafIcon } from "@/components/Icons";

export default function HomePage() {
  const preservationCount = GAME_CATALOG.length - PLAYABLE_SLUGS.length;

  return (
    <>
      <HomeHero />

      <section className="home-section home-section--catalog" aria-labelledby="catalog-heading">
        <div className="container">
          <div className="section-head">
            <div>
              <h2 id="catalog-heading" className="section-title">
                Browse the catalog
              </h2>
              <p className="section-sub">
                {PLAYABLE_SLUGS.length} title playable now, {preservationCount} more in preservation.
              </p>
            </div>
            <Link href="/games" className="text-link">
              View all games
              <ArrowRightIcon size={15} />
            </Link>
          </div>

          <div className="game-grid">
            {GAME_CATALOG.map((game) => (
              <GameCard key={game.slug} game={game} />
            ))}
          </div>
        </div>
      </section>

      <section className="home-section home-section--saves" aria-labelledby="saves-heading">
        <div className="container">
          <div className="section-head">
            <div>
              <h2 id="saves-heading" className="section-title">
                Two ways to play
              </h2>
              <p className="section-sub">
                Jump in without an account, or keep your progress across devices.
              </p>
            </div>
          </div>

          <div className="saves-grid">
            <article className="save-card">
              <span className="save-card-icon" aria-hidden="true">
                <LeafIcon size={22} />
              </span>
              <h3 className="save-card-title">Guest Play</h3>
              <p className="save-card-copy">
                Open a playable game immediately with a starter world held only in memory. Nothing
                is written to disk or the database, and progress resets when the session ends.
              </p>
            </article>

            <article className="save-card">
              <span className="save-card-icon save-card-icon--cloud" aria-hidden="true">
                <CloudIcon size={22} />
              </span>
              <h3 className="save-card-title">Google Cloud Saves</h3>
              <p className="save-card-copy">
                Sign in with Google to save your kingdom to the cloud. Your progress follows your
                account across reloads and devices, with backup checkpoints along the way.
              </p>
            </article>
          </div>

          <p className="preservation-note">
            <strong>Preservation first.</strong> 2010s Arcade runs classic Flash games in the browser
            with a self-hosted WebAssembly Ruffle runtime. Titles join the playable catalog only
            after their backend is preserved and verified.
          </p>
        </div>
      </section>
    </>
  );
}
