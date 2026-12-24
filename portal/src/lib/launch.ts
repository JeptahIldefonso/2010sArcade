import { AuthError, JWKSVerifier } from "@/lib/jwks";
import {
  SESSION_COOKIE_NAME,
  buildSessionCookieHeader,
  createGuestSession,
  createUserSession,
  refreshSession,
  signSessionToken,
  verifySessionToken,
} from "@/lib/session-cookie";

const VALID_SLUG_REGEX = /^[a-z0-9][a-z0-9_-]{0,63}$/;

export interface LaunchHandlerDeps {
  secretKeyHex: string;
  verifier: JWKSVerifier;
  accessToken?: string | null;
}

function readCookie(cookieHeader: string | null, name: string): string | null {
  if (!cookieHeader) return null;
  for (const part of cookieHeader.split(";")) {
    const trimmed = part.trim();
    const eqIdx = trimmed.indexOf("=");
    if (eqIdx === -1) continue;
    if (trimmed.slice(0, eqIdx) === name) {
      return trimmed.slice(eqIdx + 1);
    }
  }
  return null;
}

function extractBearerToken(authHeader: string | null): string | null {
  if (!authHeader) return null;
  const match = authHeader.match(/^Bearer\s+(\S+)$/i);
  return match ? match[1] : null;
}

function jsonResponse(body: Record<string, unknown>, status: number, setCookie?: string): Response {
  const headers = new Headers({
    "content-type": "application/json",
    "cache-control": "no-store",
  });
  if (setCookie) {
    headers.set("set-cookie", setCookie);
  }
  return new Response(JSON.stringify(body), { status, headers });
}

export async function handleGameLaunch(
  request: Request,
  slug: string,
  deps: LaunchHandlerDeps,
): Promise<Response> {
  if (!VALID_SLUG_REGEX.test(slug)) {
    return jsonResponse({ error: "Invalid game slug" }, 400);
  }

  let body: Record<string, unknown> = {};
  try {
    const raw = await request.text();
    if (raw.trim().length > 0) {
      const parsed = JSON.parse(raw) as unknown;
      if (parsed && typeof parsed === "object") {
        body = parsed as Record<string, unknown>;
      }
    }
  } catch {
    return jsonResponse({ error: "Invalid JSON body" }, 400);
  }

  const requestedMode = body.mode;
  const launchUrl = `/games/${slug}/`;
  const existingCookie = readCookie(request.headers.get("cookie"), SESSION_COOKIE_NAME);
  const existingSession = existingCookie
    ? verifySessionToken(existingCookie, deps.secretKeyHex)
    : null;

  if (requestedMode === "guest") {
    const guestSession =
      existingSession && existingSession.mode === "guest"
        ? refreshSession(existingSession)
        : createGuestSession();
    const signed = signSessionToken(guestSession, deps.secretKeyHex);
    return jsonResponse(
      {
        mode: "guest",
        guestId: guestSession.mode === "guest" ? guestSession.guestId : undefined,
        launchUrl,
        persistent: false,
      },
      200,
      buildSessionCookieHeader(signed),
    );
  }

  // Authenticated mode: verify Supabase asymmetric JWT once at launch.
  // Never trust raw browser `user_id`.
  const bearer = extractBearerToken(request.headers.get("authorization")) ?? deps.accessToken ?? null;
  if (!bearer) {
    if (existingSession && existingSession.mode === "user") {
      const refreshed = refreshSession(existingSession);
      const signed = signSessionToken(refreshed, deps.secretKeyHex);
      return jsonResponse(
        {
          mode: "user",
          launchUrl,
          persistent: true,
        },
        200,
        buildSessionCookieHeader(signed),
      );
    }
    return jsonResponse({ error: "Authentication required" }, 401);
  }

  let verifiedUserId: string;
  try {
    verifiedUserId = await deps.verifier.verify(bearer);
  } catch (err) {
    const message = err instanceof AuthError ? err.message : "Invalid authentication token";
    return jsonResponse({ error: message }, 401);
  }

  const userSession = createUserSession(verifiedUserId);
  const signed = signSessionToken(userSession, deps.secretKeyHex);
  return jsonResponse(
    {
      mode: "user",
      launchUrl,
      persistent: true,
    },
    200,
    buildSessionCookieHeader(signed),
  );
}
