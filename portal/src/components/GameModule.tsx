"use client";

import Link from "next/link";
import { GAME_CATALOG, type GameEntry } from "@/lib/catalog";
import { usePortal } from "@/components/portal-context";
import { GameCard } from "@/components/GameCard";
import { ArrowUpRightIcon, GamepadIcon, GoogleIcon, PlayIcon } from "@/components/Icons";

interface GameModuleProps {
  game: GameEntry;
}

export function GameModule({ game }: GameModuleProps) {
  const { isLoggedIn, busy, launchGame, signInWithGoogle } = usePortal();
  const isPlayable = game.status === "playable";
  const relatedGames = GAME_CATALOG.filter((entry) => entry.slug !== game.slug);
  const catalogIndex = GAME_CATALOG.findIndex((entry) => entry.slug === game.slug);
  const plateNumber = catalogIndex >= 0 ? String(catalogIndex + 1).padStart(2, "0") : null;

  return (
    <div className="game-module">
      <div className="container">
        <nav className="breadcrumbs" aria-label="Breadcrumb">
          <Link href="/">Home</Link>
          <span className="breadcrumb-sep" aria-hidden="true">
            /
          </span>
          <Link href="/games">Games</Link>
          <span className="breadcrumb-sep" aria-hidden="true">
            /
          </span>
          <span aria-current="page">{game.title}</span>
        </nav>

        <section className="game-module-hero" aria-labelledby="game-title">
          <div className="game-module-media">
            <img
              src={game.cover}
              alt={game.coverAlt}
              width={1280}
              height={720}
              className="game-module-cover"
            />
          </div>

          <div className="game-module-panel">
            <div className="game-module-meta">
              <span className={`status-badge status-badge--${game.status}`}>
                <span className="status-dot" aria-hidden="true" />
                {game.statusLabel}
              </span>
              {plateNumber && (
                <span className="plate-index" aria-hidden="true">
                  {plateNumber}
                </span>
              )}
            </div>
            <h1 id="game-title" className="game-module-title">
              {game.title}
            </h1>
            <p className="game-module-tagline">{game.tagline}</p>
            <ul className="game-card-tags game-module-tags" aria-label="Genres">
              {game.genres.map((genre) => (
                <li key={genre} className="tag">
                  {genre}
                </li>
              ))}
            </ul>

            <div className="game-module-action">
              {isPlayable ? (
                isLoggedIn ? (
                  <>
                    <button
                      type="button"
                      className="btn btn--primary btn--lg"
                      onClick={() => void launchGame(game.slug, "user")}
                      disabled={busy}
                    >
                      <PlayIcon size={15} />
                      Play {game.title}
                    </button>
                    <p className="action-note">
                      Cloud saves are active. Your progress is tied to your Google account.
                    </p>
                  </>
                ) : (
                  <>
                    <div className="action-row">
                      <button
                        type="button"
                        className="btn btn--primary btn--lg"
                        onClick={() => void launchGame(game.slug, "guest")}
                        disabled={busy}
                      >
                        <GamepadIcon size={17} className="btn-icon" />
                        Play as Guest
                      </button>
                      <button
                        type="button"
                        className="btn btn--paper btn--lg btn--google"
                        onClick={() => void signInWithGoogle()}
                        disabled={busy}
                      >
                        <GoogleIcon size={15} className="btn-icon" />
                        Sign in with Google
                      </button>
                    </div>
                    <p className="action-note">
                      Guest sessions are held in memory and reset when you leave. Sign in with Google
                      to keep your progress.
                    </p>
                  </>
                )
              ) : (
                <div className="not-playable-box">
                  <p className="not-playable-title">Not yet playable</p>
                  <p className="not-playable-copy">
                    This title is still in preservation and does not have a playable build in the
                    portal yet.
                  </p>
                </div>
              )}
            </div>
          </div>
        </section>

        <div className="game-module-info">
          <section className="info-panel" aria-labelledby="about-heading">
            <h2 id="about-heading" className="info-panel-title">
              About this game
            </h2>
            <p className="info-panel-copy">{game.description}</p>
          </section>

          <section className="status-panel" aria-labelledby="preservation-heading">
            <h2 id="preservation-heading" className="info-panel-title">
              Preservation status
            </h2>
            <dl className="status-list">
              <div className="status-row">
                <dt>Status</dt>
                <dd>{game.statusLabel}</dd>
              </div>
              <div className="status-row">
                <dt>Runtime</dt>
                <dd>{game.runtime}</dd>
              </div>
              <div className="status-row">
                <dt>Backend</dt>
                <dd>{game.backend}</dd>
              </div>
              <div className="status-row">
                <dt>Save modes</dt>
                <dd>{game.saveModes}</dd>
              </div>
              <div className="status-row">
                <dt>Notes</dt>
                <dd>{game.statusDetail}</dd>
              </div>
            </dl>
          </section>
        </div>

        <section className="related-games" aria-labelledby="related-heading">
          <div className="section-head">
            <div>
              <h2 id="related-heading" className="section-title">
                More from the catalog
              </h2>
              <p className="section-sub">Other titles in the 2010s Arcade preservation queue.</p>
            </div>
            <Link href="/games" className="text-link">
              <span>View all games</span>
              <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                <ArrowUpRightIcon size={12} />
              </span>
            </Link>
          </div>
          <div className="game-grid">
            {relatedGames.map((related) => (
              <GameCard key={related.slug} game={related} />
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
