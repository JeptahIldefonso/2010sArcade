import Link from "next/link";
import { GAME_CATALOG, PLAYABLE_SLUGS } from "@/lib/catalog";
import { HomeHero } from "@/components/HomeHero";
import { GameCard } from "@/components/GameCard";
import { ArrowUpRightIcon, CloudIcon, LeafIcon } from "@/components/Icons";

export default function HomePage() {
  const preservationCount = GAME_CATALOG.length - PLAYABLE_SLUGS.length;

  return (
    <>
      <HomeHero />

      <section className="home-section home-section--catalog" aria-labelledby="catalog-heading">
        <div className="container">
          <div className="section-head">
            <div>
              <div className="section-heading-group">
                <span className="section-index" aria-hidden="true">
                  01
                </span>
                <h2 id="catalog-heading" className="section-title">
                  The collection
                </h2>
              </div>
              <p className="section-sub">
                {preservationCount > 0
                  ? `${PLAYABLE_SLUGS.length} ${PLAYABLE_SLUGS.length === 1 ? "title" : "titles"} playable now, ${preservationCount} more in preservation.`
                  : `${PLAYABLE_SLUGS.length} ${PLAYABLE_SLUGS.length === 1 ? "title" : "titles"} playable now on 2010s Arcade.`}
              </p>
            </div>
            <Link href="/games" className="text-link">
              <span>View all games</span>
              <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                <ArrowUpRightIcon size={12} />
              </span>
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
              <div className="section-heading-group">
                <span className="section-index" aria-hidden="true">
                  02
                </span>
                <h2 id="saves-heading" className="section-title">
                  Two ways to play
                </h2>
              </div>
              <p className="section-sub">
                Jump in without an account, or keep your progress across devices.
              </p>
            </div>
          </div>

          <div className="saves-grid">
            <article className="save-card">
              <div className="save-card-head">
                <span className="save-card-icon" aria-hidden="true">
                  <LeafIcon size={18} />
                </span>
                <span className="plate-index" aria-hidden="true">
                  A
                </span>
              </div>
              <h3 className="save-card-title">Guest Play</h3>
              <p className="save-card-copy">
                Open a playable game immediately with a starter world held only in memory. Nothing
                is written to disk or the database, and progress resets when the session ends.
              </p>
            </article>

            <article className="save-card">
              <div className="save-card-head">
                <span className="save-card-icon save-card-icon--cloud" aria-hidden="true">
                  <CloudIcon size={18} />
                </span>
                <span className="plate-index" aria-hidden="true">
                  B
                </span>
              </div>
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
