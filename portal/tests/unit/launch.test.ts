import { describe, expect, it } from "vitest";
import { exportJWK, generateKeyPair, SignJWT } from "jose";
import { handleGameLaunch } from "@/lib/launch";
import { JWKSVerifier } from "@/lib/jwks";
import { SESSION_COOKIE_NAME, verifySessionToken } from "@/lib/session-cookie";

const SUPABASE_URL = "https://example.supabase.co";
const ISSUER = `${SUPABASE_URL}/auth/v1`;
const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const TEST_USER_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

describe("POST /api/games/[slug]/launch handler", () => {
  it("issues an ephemeral HttpOnly; SameSite=Lax; Secure guest cookie with zero DB calls", async () => {
    let dbCalled = false;
    const req = new Request("https://arcade.local/api/games/social_empires/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest", user_id: TEST_USER_ID }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => {
        dbCalled = true;
        return { keys: [] };
      },
    });

    const res = await handleGameLaunch(req, "social_empires", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    expect(dbCalled).toBe(false);

    const setCookie = res.headers.get("set-cookie") ?? "";
    expect(setCookie).toContain(`${SESSION_COOKIE_NAME}=`);
    expect(setCookie).toContain("HttpOnly");
    expect(setCookie).toContain("SameSite=Lax");
    expect(setCookie).toContain("Secure");

    const data = (await res.json()) as Record<string, unknown>;
    expect(data.mode).toBe("guest");
    expect(String(data.guestId)).toMatch(/^guest_[0-9a-f]{24,}$/);
    expect(data.launchUrl).toBe("/games/social_empires/");
    expect(JSON.stringify(data)).not.toContain(TEST_USER_ID);
  });

  it("verifies Supabase RS256 JWT once at launch and mints a user cookie without leaking JWT", async () => {
    const { publicKey, privateKey } = await generateKeyPair("RS256");
    const jwk = { ...(await exportJWK(publicKey)), kid: "rsa-launch", alg: "RS256", use: "sig" };
    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [jwk] }),
    });

    const jwtToken = await new SignJWT({ role: "authenticated" })
      .setProtectedHeader({ alg: "RS256", kid: "rsa-launch" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience("authenticated")
      .setExpirationTime("5m")
      .sign(privateKey);

    const req = new Request("https://arcade.local/api/games/social_empires/launch", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        authorization: `Bearer ${jwtToken}`,
      },
      body: JSON.stringify({ mode: "user" }),
    });

    const res = await handleGameLaunch(req, "social_empires", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    const setCookie = res.headers.get("set-cookie") ?? "";
    expect(setCookie).toContain("HttpOnly");
    expect(setCookie).toContain("SameSite=Lax");
    expect(setCookie).toContain("Secure");

    const cookieMatch = setCookie.match(new RegExp(`${SESSION_COOKIE_NAME}=([^;]+)`));
    expect(cookieMatch).not.toBeNull();
    const session = verifySessionToken(cookieMatch![1], SECRET_HEX);
    expect(session?.mode).toBe("user");
    if (session?.mode === "user") {
      expect(session.userId).toBe(TEST_USER_ID);
      expect(session.leaseId).toMatch(/^[0-9a-f-]{36}$/);
    }

    const bodyText = await res.text();
    expect(bodyText).not.toContain(jwtToken);
    expect(JSON.parse(bodyText).launchUrl).toBe("/games/social_empires/");
  });

  it("rejects raw browser user_id without a valid JWT", async () => {
    const req = new Request("https://arcade.local/api/games/social_empires/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "user", user_id: TEST_USER_ID }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "social_empires", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(401);
  });

  it("rejects invalid game slugs", async () => {
    const req = new Request("https://arcade.local/api/games/bad/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "../admin", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(400);
  });

  it("rejects invalid Bearer JWTs with 401", async () => {
    const req = new Request("https://arcade.local/api/games/social_empires/launch", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        authorization: "Bearer invalid.jwt.token",
      },
      body: JSON.stringify({ mode: "user" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "social_empires", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(401);
  });

  it("launches social_wars guest session targeting /games/social_wars/", async () => {
    const req = new Request("https://arcade.local/api/games/social_wars/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "social_wars", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    const data = (await res.json()) as Record<string, unknown>;
    expect(data.mode).toBe("guest");
    expect(data.launchUrl).toBe("/games/social_wars/");
    expect(data.persistent).toBe(false);
  });

  it("launches empires_and_allies guest session targeting /games/empires_and_allies/", async () => {
    const req = new Request("https://arcade.local/api/games/empires_and_allies/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "empires_and_allies", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    const data = (await res.json()) as Record<string, unknown>;
    expect(data.mode).toBe("guest");
    expect(data.launchUrl).toBe("/games/empires_and_allies/");
    expect(data.persistent).toBe(false);
  });

  it("launches farmville_1 guest session targeting /games/farmville_1/", async () => {
    const req = new Request("https://arcade.local/api/games/farmville_1/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "farmville_1", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    const data = (await res.json()) as Record<string, unknown>;
    expect(data.mode).toBe("guest");
    expect(data.launchUrl).toBe("/games/farmville_1/");
    expect(data.persistent).toBe(false);
  });

  it("launches cityville guest session targeting /games/cityville/", async () => {
    const req = new Request("https://arcade.local/api/games/cityville/launch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ mode: "guest" }),
    });

    const verifier = new JWKSVerifier(SUPABASE_URL, { fetcher: async () => ({ keys: [] }) });
    const res = await handleGameLaunch(req, "cityville", {
      secretKeyHex: SECRET_HEX,
      verifier,
    });

    expect(res.status).toBe(200);
    const data = (await res.json()) as Record<string, unknown>;
    expect(data.mode).toBe("guest");
    expect(data.launchUrl).toBe("/games/cityville/");
    expect(data.persistent).toBe(false);
  });
});
