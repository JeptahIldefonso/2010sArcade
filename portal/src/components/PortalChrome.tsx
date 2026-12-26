"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import { getGameBySlug } from "@/lib/catalog";
import { InfoIcon, CloseIcon } from "@/components/Icons";
import { SiteHeader } from "@/components/SiteHeader";
import { SiteFooter } from "@/components/SiteFooter";
import { GameStage } from "@/components/GameStage";
import {
  PortalContext,
  type LaunchMode,
  type LaunchState,
  type PortalContextValue,
} from "@/components/portal-context";

const GUEST_CAUTION_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

interface PortalChromeProps {
  initialUserEmail: string | null;
  children: ReactNode;
}

export function PortalChrome({ initialUserEmail, children }: PortalChromeProps) {
  const [userEmail, setUserEmail] = useState<string | null>(initialUserEmail);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [launch, setLaunch] = useState<LaunchState | null>(null);
  const stageRef = useRef<HTMLElement | null>(null);
  const isLoggedIn = userEmail !== null;

  useEffect(() => {
    if (!launch) return;
    const timeoutId = window.setTimeout(() => {
      const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      stageRef.current?.scrollIntoView({
        behavior: reduceMotion ? "auto" : "smooth",
        block: "start",
      });
    }, 80);
    return () => window.clearTimeout(timeoutId);
  }, [launch]);

  const signInWithGoogle = useCallback(async () => {
    setError(null);
    setBusy(true);
    try {
      const supabase = createSupabaseBrowserClient();
      const { error: authError } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: `${window.location.origin}/auth/callback`,
        },
      });
      if (authError) {
        setError(authError.message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start Google sign-in");
    } finally {
      setBusy(false);
    }
  }, []);

  const logout = useCallback(async () => {
    setError(null);
    setBusy(true);
    try {
      const response = await fetch("/api/auth/logout", { method: "POST" });
      if (!response.ok) {
        throw new Error(`Logout failed (${response.status})`);
      }
      setUserEmail(null);
      setLaunch(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Logout failed");
    } finally {
      setBusy(false);
    }
  }, []);

  const launchGame = useCallback(async (slug: string, mode: LaunchMode) => {
    const game = getGameBySlug(slug);
    if (!game || game.status !== "playable") {
      setError("This game is not playable yet.");
      return;
    }

    setError(null);
    setBusy(true);
    try {
      const response = await fetch(`/api/games/${slug}/launch`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      const data = (await response.json()) as {
        error?: string;
        launchUrl?: string;
        guestId?: string;
      };
      if (!response.ok || !data.launchUrl) {
        setError(data.error ?? `Launch failed (${response.status})`);
        return;
      }
      setLaunch({
        slug,
        mode,
        launchUrl: data.launchUrl,
        guestId: mode === "guest" ? (data.guestId ?? null) : null,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Launch failed");
    } finally {
      setBusy(false);
    }
  }, []);

  const closeGame = useCallback(() => {
    setLaunch(null);
  }, []);

  const contextValue = useMemo<PortalContextValue>(
    () => ({
      userEmail,
      isLoggedIn,
      busy,
      launch,
      signInWithGoogle,
      logout,
      launchGame,
      closeGame,
    }),
    [userEmail, isLoggedIn, busy, launch, signInWithGoogle, logout, launchGame, closeGame],
  );

  return (
    <PortalContext.Provider value={contextValue}>
      <div className={launch ? "site-shell site-shell--playing" : "site-shell"}>
        <div className="paper-fiber-grain" aria-hidden="true" />
        <a href="#main" className="skip-link">
          Skip to content
        </a>

        <SiteHeader />

        {!isLoggedIn && (
          <div
            className="guest-strip"
            role="status"
            aria-live="polite"
            data-testid="guest-caution-banner"
          >
            <div className="guest-strip-inner">
              <InfoIcon size={16} className="guest-strip-icon" />
              <p>{GUEST_CAUTION_TEXT}</p>
            </div>
          </div>
        )}

        {error && (
          <div className="alert-bar" role="alert">
            <div className="alert-bar-inner">
              <span>{error}</span>
              <button
                type="button"
                className="alert-dismiss"
                aria-label="Dismiss error"
                onClick={() => setError(null)}
              >
                <CloseIcon size={15} />
              </button>
            </div>
          </div>
        )}

        <main id="main" className="site-main">
          {launch && <GameStage launch={launch} stageRef={stageRef} onExit={closeGame} />}
          {children}
        </main>

        <SiteFooter />
      </div>
    </PortalContext.Provider>
  );
}
