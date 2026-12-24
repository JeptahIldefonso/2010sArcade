"use client";

import { useState } from "react";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";

const GUEST_CAUTION_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

const DEFAULT_GAME_SLUG = "social_empires";

interface ArcadeShellProps {
  initialUserEmail: string | null;
}

export function ArcadeShell({ initialUserEmail }: ArcadeShellProps) {
  const [userEmail, setUserEmail] = useState<string | null>(initialUserEmail);
  const [guestId, setGuestId] = useState<string | null>(null);
  const [launchUrl, setLaunchUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isLoggedIn = userEmail !== null;

  async function handleGoogleSignIn() {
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
  }

  async function handleLogout() {
    setError(null);
    setBusy(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      setUserEmail(null);
      setGuestId(null);
      setLaunchUrl(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Logout failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleLaunch(mode: "user" | "guest") {
    setError(null);
    setBusy(true);
    try {
      const response = await fetch(`/api/games/${DEFAULT_GAME_SLUG}/launch`, {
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
      setGuestId(mode === "guest" ? (data.guestId ?? null) : null);
      setLaunchUrl(data.launchUrl);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Launch failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <header>
        <h1>2010s Arcade</h1>
        <div>
          {isLoggedIn ? (
            <>
              <span>Signed in as {userEmail}</span>{" "}
              <button type="button" onClick={() => handleLaunch("user")} disabled={busy}>
                Play Social Empires
              </button>{" "}
              <button type="button" onClick={handleLogout} disabled={busy}>
                Logout
              </button>
            </>
          ) : (
            <>
              <button type="button" onClick={handleGoogleSignIn} disabled={busy}>
                Sign in with Google
              </button>{" "}
              <button type="button" onClick={() => handleLaunch("guest")} disabled={busy}>
                Play as Guest
              </button>
            </>
          )}
        </div>
      </header>

      {!isLoggedIn && (
        <div role="status" aria-live="polite" data-testid="guest-caution-banner">
          {GUEST_CAUTION_TEXT}
        </div>
      )}

      {guestId && <p>Guest session: {guestId}</p>}
      {error && <p role="alert">{error}</p>}

      {launchUrl ? (
        <iframe
          data-testid="game-frame"
          title="2010s Arcade Game"
          src={launchUrl}
          width="960"
          height="640"
        />
      ) : (
        <p>Select Play as Guest or Sign in with Google to launch Social Empires.</p>
      )}
    </main>
  );
}
