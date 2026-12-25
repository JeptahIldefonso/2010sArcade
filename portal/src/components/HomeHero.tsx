"use client";

import Link from "next/link";
import { getGameBySlug } from "@/lib/catalog";
import { usePortal } from "@/components/portal-context";
import { ArrowUpRightIcon, GamepadIcon, GoogleIcon, PlayIcon } from "@/components/Icons";

const FEATURED_SLUG = "social_empires";

export function HomeHero() {
  const { isLoggedIn, busy, launchGame, signInWithGoogle } = usePortal();
  const featured = getGameBySlug(FEATURED_SLUG);

  return (
    <section className="home-hero" id="start" aria-labelledby="home-title">
      <svg
        className="hero-compass-line"
        viewBox="0 0 1440 680"
        fill="none"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
      >
        <path
          d="M -80 620 Q 520 -120 1520 260"
          stroke="#141413"
          strokeWidth="1"
          strokeOpacity="0.1"
        />
        <circle
          cx="980"
          cy="140"
          r="520"
          stroke="#141413"
          strokeWidth="0.75"
          strokeOpacity="0.045"
        />
      </svg>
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
                  <span>View game page</span>
                  <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                    <ArrowUpRightIcon size={12} />
                  </span>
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
                  <div className="hero-feature-meta">
                    <span className="plate-index" aria-hidden="true">
                      01
                    </span>
                    <p className="hero-feature-label">Featured game</p>
                  </div>
                  <p className="hero-feature-title">{featured.title}</p>
                </div>
                <span className="hero-feature-link">
                  <span>Open game page</span>
                  <span className="arrow-circle" aria-hidden="true">
                    <ArrowUpRightIcon size={13} />
                  </span>
                </span>
              </div>
            </Link>
          </aside>
        )}
      </div>
    </section>
  );
}
