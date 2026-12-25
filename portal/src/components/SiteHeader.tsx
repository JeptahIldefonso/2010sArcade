"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { GAME_CATALOG } from "@/lib/catalog";
import { usePortal } from "@/components/portal-context";
import { ArrowUpRightIcon, ChevronDownIcon, CloseIcon, MenuIcon } from "@/components/Icons";

function navLinkClass(active: boolean): string {
  return active ? "nav-link nav-link--active" : "nav-link";
}

export function SiteHeader() {
  const pathname = usePathname();
  const { userEmail, isLoggedIn, busy, logout } = usePortal();
  const [titlesOpen, setTitlesOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const titlesRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setTitlesOpen(false);
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!titlesOpen && !mobileOpen) return;

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setTitlesOpen(false);
        setMobileOpen(false);
      }
    }

    function handlePointerDown(event: PointerEvent) {
      if (
        titlesOpen &&
        titlesRef.current &&
        event.target instanceof Node &&
        !titlesRef.current.contains(event.target)
      ) {
        setTitlesOpen(false);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("pointerdown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("pointerdown", handlePointerDown);
    };
  }, [titlesOpen, mobileOpen]);

  const homeActive = pathname === "/";
  const titlesActive = pathname.startsWith("/game/");
  const accountActive = pathname === "/account";

  return (
    <header className="site-header">
      <div className="header-inner">
        <Link href="/" className="brand" aria-label="2010s Arcade home">
          <span className="brand-mark" aria-hidden="true">
            10s
          </span>
          <span className="brand-name">2010s Arcade</span>
        </Link>

        <nav className="primary-nav" aria-label="Primary">
          <Link href="/" className={navLinkClass(homeActive)} aria-current={homeActive ? "page" : undefined}>
            Home
          </Link>
          <Link
            href="/games"
            className={navLinkClass(pathname === "/games")}
            aria-current={pathname === "/games" ? "page" : undefined}
          >
            Games
          </Link>
          <Link
            href="/account"
            className={navLinkClass(accountActive)}
            aria-current={accountActive ? "page" : undefined}
          >
            Account
          </Link>
          <div className="titles-menu" ref={titlesRef}>
            <button
              type="button"
              className={`nav-link nav-link--button${titlesActive || titlesOpen ? " nav-link--active" : ""}`}
              aria-expanded={titlesOpen}
              aria-controls="titles-menu-panel"
              onClick={() => setTitlesOpen((open) => !open)}
            >
              Titles
              <ChevronDownIcon size={13} className={titlesOpen ? "chevron chevron--open" : "chevron"} />
            </button>
            {titlesOpen && (
              <div id="titles-menu-panel" className="titles-panel">
                <p className="titles-panel-label">Game pages</p>
                <ul className="titles-panel-list">
                  {GAME_CATALOG.map((game, index) => (
                    <li key={game.slug}>
                      <Link href={`/game/${game.slug}`} className="title-menu-link" onClick={() => setTitlesOpen(false)}>
                        <img
                          src={game.cover}
                          alt=""
                          width={72}
                          height={40}
                          className="title-menu-cover"
                        />
                        <span className="title-menu-copy">
                          <span className="title-menu-title">{game.title}</span>
                          <span className={`title-menu-status title-menu-status--${game.status}`}>
                            <span className="status-dot" aria-hidden="true" />
                            {game.statusLabel}
                          </span>
                        </span>
                        <span className="title-menu-index" aria-hidden="true">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
                <Link href="/games" className="titles-panel-all" onClick={() => setTitlesOpen(false)}>
                  <span>Browse all games</span>
                  <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                    <ArrowUpRightIcon size={12} />
                  </span>
                </Link>
              </div>
            )}
          </div>
        </nav>

        <div className="header-account">
          {isLoggedIn ? (
            <>
              <span className="header-user" title={userEmail ?? undefined}>
                Signed in as {userEmail}
              </span>
              <button
                type="button"
                className="header-logout"
                onClick={() => void logout()}
                disabled={busy}
              >
                Logout
              </button>
            </>
          ) : (
            <Link href="/#start" className="header-signin">
              <span>Sign in</span>
              <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                <ArrowUpRightIcon size={12} />
              </span>
            </Link>
          )}
        </div>

        <button
          type="button"
          className="mobile-menu-button"
          aria-label={mobileOpen ? "Close menu" : "Open menu"}
          aria-expanded={mobileOpen}
          aria-controls="mobile-nav-panel"
          onClick={() => setMobileOpen((open) => !open)}
        >
          {mobileOpen ? <CloseIcon size={20} /> : <MenuIcon size={20} />}
        </button>
      </div>

      {mobileOpen && (
        <div id="mobile-nav-panel" className="mobile-panel">
          <nav className="mobile-nav" aria-label="Mobile">
            <Link
              href="/"
              className={navLinkClass(homeActive)}
              aria-current={homeActive ? "page" : undefined}
              onClick={() => setMobileOpen(false)}
            >
              Home
            </Link>
            <Link
              href="/games"
              className={navLinkClass(pathname === "/games")}
              aria-current={pathname === "/games" ? "page" : undefined}
              onClick={() => setMobileOpen(false)}
            >
              Games
            </Link>
            <Link
              href="/account"
              className={navLinkClass(accountActive)}
              aria-current={accountActive ? "page" : undefined}
              onClick={() => setMobileOpen(false)}
            >
              Account
            </Link>

            <p className="mobile-heading">Game pages</p>
            <ul className="mobile-titles">
              {GAME_CATALOG.map((game) => (
                <li key={game.slug}>
                  <Link
                    href={`/game/${game.slug}`}
                    className="mobile-title-link"
                    onClick={() => setMobileOpen(false)}
                  >
                    <span className="mobile-title-name">{game.title}</span>
                    <span className={`mobile-title-status mobile-title-status--${game.status}`}>
                      <span className="status-dot" aria-hidden="true" />
                      {game.statusLabel}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>

            <div className="mobile-account">
              {isLoggedIn ? (
                <>
                  <span className="header-user">Signed in as {userEmail}</span>
                  <button
                    type="button"
                    className="header-logout"
                    onClick={() => {
                      setMobileOpen(false);
                      void logout();
                    }}
                    disabled={busy}
                  >
                    Logout
                  </button>
                </>
              ) : (
                <Link href="/#start" className="header-signin" onClick={() => setMobileOpen(false)}>
                  <span>Sign in</span>
                  <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                    <ArrowUpRightIcon size={12} />
                  </span>
                </Link>
              )}
            </div>
          </nav>
        </div>
      )}
    </header>
  );
}
