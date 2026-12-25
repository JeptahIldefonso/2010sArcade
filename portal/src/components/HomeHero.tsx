"use client";

import Link from "next/link";
import { getGameBySlug } from "@/lib/catalog";
import { usePortal } from "@/components/portal-context";
import { ArrowRightIcon, GamepadIcon, GoogleIcon, PlayIcon } from "@/components/Icons";

const FEATURED_SLUG = "social_empires";

export function HomeHero() {
  const { isLoggedIn, busy, launchGame, signInWithGoogle } = usePortal();
  const featured = getGameBySlug(FEATURED_SLUG);

  return (
    <section className="home-hero" id="start" aria-labelledby="home-title">
      <div className="container hero-grid">
        <div className="hero-copy">
          <p className="hero-kicker">Flash-era worlds, back in the browser</p>
          <h1 id="home-title" className="hero-title">
            2010s Arcade
          </h1>
          <p className="hero-lead">
            Classic 2010s Flash games, preserved and playable in your browser — no plugins, no
            downloads. Start with <strong>Social Empires</strong> as a Guest, or sign in with Google
            to keep your progress in the cloud.
          </p>

          <div className="hero-actions">
            {isLoggedIn ? (
              <>
                <button
                  type="button"
                  className="btn btn--primary btn--lg"
                  onClick={() => void launchGame(FEATURED_SLUG, "user")}
                  disabled={busy}
                >
                  <PlayIcon size={15} />
                  Play Social Empires
                </button>
                <Link href={`/game/${FEATURED_SLUG}`} className="btn btn--paper btn--lg">
                  View game page
                  <ArrowRightIcon size={15} />
                </Link>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn--primary btn--lg"
                  onClick={() => void launchGame(FEATURED_SLUG, "guest")}
                  disabled={busy}
                >
                  <GamepadIcon size={18} />
                  Play as Guest
                </button>
                <button
                  type="button"
                  className="btn btn--paper btn--lg btn--google"
                  onClick={() => void signInWithGoogle()}
                  disabled={busy}
                >
                  <GoogleIcon size={17} />
                  Sign in with Google
                </button>
              </>
            )}
          </div>

          <ul className="hero-facts" aria-label="Platform facts">
            <li>WebAssembly Ruffle runtime</li>
            <li>No Flash plugin required</li>
            <li>Cloud saves with Google</li>
          </ul>
        </div>

        {featured && (
          <aside className="hero-feature" aria-label="Featured playable game">
            <Link href={`/game/${featured.slug}`} className="hero-feature-card">
              <div className="hero-feature-media">
                <img
                  src={featured.cover}
                  alt={featured.coverAlt}
                  width={1280}
                  height={720}
                  className="hero-feature-cover"
                />
                <span className="status-badge status-badge--playable">
                  <span className="status-dot" aria-hidden="true" />
                  Playable now
                </span>
              </div>
              <div className="hero-feature-body">
                <div>
                  <p className="hero-feature-label">Featured game</p>
                  <p className="hero-feature-title">{featured.title}</p>
                </div>
                <span className="hero-feature-link">
                  Open game page
                  <ArrowRightIcon size={15} />
                </span>
              </div>
            </Link>
          </aside>
        )}
      </div>
    </section>
  );
}
