import { describe, expect, it } from "vitest";
import { exportJWK, generateKeyPair, SignJWT } from "jose";
import { JWKSVerifier, AuthError } from "@/lib/jwks";
import {
  SESSION_COOKIE_NAME,
  SESSION_TTL_SECONDS,
  buildSessionCookieHeader,
  createGuestSession,
  createUserSession,
  refreshSession,
  signSessionToken,
  verifySessionToken,
} from "@/lib/session-cookie";

const SUPABASE_URL = "https://example.supabase.co";
const ISSUER = `${SUPABASE_URL}/auth/v1`;
const AUDIENCE = "authenticated";
const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const TEST_USER_ID = "11111111-2222-3333-4444-555555555555";

describe("JWKSVerifier (asymmetric Supabase JWT verification)", () => {
  it("accepts a valid RS256 token and returns the sub UUID", async () => {
    const { publicKey, privateKey } = await generateKeyPair("RS256");
    const jwk = { ...(await exportJWK(publicKey)), kid: "rsa-1", alg: "RS256", use: "sig" };
    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [jwk] }),
    });

    const token = await new SignJWT({ role: "authenticated" })
      .setProtectedHeader({ alg: "RS256", kid: "rsa-1" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setExpirationTime("5m")
      .sign(privateKey);

    await expect(verifier.verify(token)).resolves.toBe(TEST_USER_ID);
  });

  it("accepts a valid ES256 token and returns the sub UUID", async () => {
    const { publicKey, privateKey } = await generateKeyPair("ES256");
    const jwk = { ...(await exportJWK(publicKey)), kid: "ec-1", alg: "ES256", use: "sig" };
    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [jwk] }),
    });

    const token = await new SignJWT({ role: "authenticated" })
      .setProtectedHeader({ alg: "ES256", kid: "ec-1" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setExpirationTime("5m")
      .sign(privateKey);

    await expect(verifier.verify(token)).resolves.toBe(TEST_USER_ID);
  });

  it("rejects HS256 symmetric tokens even if a key is available", async () => {
    const secret = new TextEncoder().encode("super-secret-symmetric-key-32-bytes!");
    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [] }),
    });

    const token = await new SignJWT({ role: "authenticated" })
      .setProtectedHeader({ alg: "HS256", kid: "hs-1" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setExpirationTime("5m")
      .sign(secret);

    await expect(verifier.verify(token)).rejects.toThrow(AuthError);
  });

  it("rejects alg=none unsigned tokens", async () => {
    const header = Buffer.from(JSON.stringify({ alg: "none", typ: "JWT" })).toString("base64url");
    const payload = Buffer.from(
      JSON.stringify({
        sub: TEST_USER_ID,
        iss: ISSUER,
        aud: AUDIENCE,
        exp: Math.floor(Date.now() / 1000) + 300,
      }),
    ).toString("base64url");

    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [] }),
    });

    await expect(verifier.verify(`${header}.${payload}.`)).rejects.toThrow(AuthError);
  });

  it("rejects expired tokens, wrong issuer, wrong audience, and non-UUID sub", async () => {
    const { publicKey, privateKey } = await generateKeyPair("ES256");
    const jwk = { ...(await exportJWK(publicKey)), kid: "ec-check", alg: "ES256", use: "sig" };
    const verifier = new JWKSVerifier(SUPABASE_URL, {
      fetcher: async () => ({ keys: [jwk] }),
    });

    const expired = await new SignJWT({})
      .setProtectedHeader({ alg: "ES256", kid: "ec-check" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setExpirationTime(Math.floor(Date.now() / 1000) - 60)
      .sign(privateKey);
    await expect(verifier.verify(expired)).rejects.toThrow(AuthError);

    const wrongIss = await new SignJWT({})
      .setProtectedHeader({ alg: "ES256", kid: "ec-check" })
      .setSubject(TEST_USER_ID)
      .setIssuer("https://evil.example/auth/v1")
      .setAudience(AUDIENCE)
      .setExpirationTime("5m")
      .sign(privateKey);
    await expect(verifier.verify(wrongIss)).rejects.toThrow(AuthError);

    const wrongAud = await new SignJWT({})
      .setProtectedHeader({ alg: "ES256", kid: "ec-check" })
      .setSubject(TEST_USER_ID)
      .setIssuer(ISSUER)
      .setAudience("anon")
      .setExpirationTime("5m")
      .sign(privateKey);
    await expect(verifier.verify(wrongAud)).rejects.toThrow(AuthError);

    const badSub = await new SignJWT({})
      .setProtectedHeader({ alg: "ES256", kid: "ec-check" })
      .setSubject("not-a-uuid")
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setExpirationTime("5m")
      .sign(privateKey);
    await expect(verifier.verify(badSub)).rejects.toThrow(AuthError);
  });
});

describe("session-cookie (256-bit APP_SECRET_KEY sliding cookies)", () => {
  it("signs, verifies, and slides expiry for user sessions", () => {
    const t0 = 1_700_000_000;
    const payload = createUserSession(TEST_USER_ID, t0);
    const token = signSessionToken(payload, SECRET_HEX);
    const parsed = verifySessionToken(token, SECRET_HEX, t0 + 10);

    expect(parsed).toEqual(payload);
    expect(parsed?.mode).toBe("user");
    expect(parsed?.exp).toBe(t0 + SESSION_TTL_SECONDS);

    const refreshed = refreshSession(payload, t0 + 600);
    expect(refreshed.exp).toBe(t0 + 600 + SESSION_TTL_SECONDS);
    if (refreshed.mode === "user" && payload.mode === "user") {
      expect(refreshed.userId).toBe(payload.userId);
      expect(refreshed.leaseId).toBe(payload.leaseId);
    }
  });

  it("mints ephemeral guest_<random_id> sessions uniquely", () => {
    const g1 = createGuestSession(1_700_000_000);
    const g2 = createGuestSession(1_700_000_000);

    expect(g1.mode).toBe("guest");
    expect(g1.guestId).toMatch(/^guest_[0-9a-f]{24,}$/);
    expect(g2.guestId).not.toBe(g1.guestId);

    const token = signSessionToken(g1, SECRET_HEX);
    const verified = verifySessionToken(token, SECRET_HEX, 1_700_000_010);
    expect(verified).toEqual(g1);
  });

  it("rejects tampered cookies, expired cookies, and short APP_SECRET_KEY", () => {
    const payload = createGuestSession(1_700_000_000);
    const token = signSessionToken(payload, SECRET_HEX);
    const [body, sig] = token.split(".");

    expect(verifySessionToken(`${body}x.${sig}`, SECRET_HEX, 1_700_000_001)).toBeNull();
    expect(verifySessionToken(`${body}.${sig?.slice(0, -1)}a`, SECRET_HEX, 1_700_000_001)).toBeNull();
    expect(verifySessionToken(token, SECRET_HEX, payload.exp + 1)).toBeNull();
    expect(() => signSessionToken(payload, "too-short")).toThrow(/APP_SECRET_KEY/);
  });

  it("builds HttpOnly; SameSite=Lax; Secure Set-Cookie header", () => {
    const header = buildSessionCookieHeader("signed-token");
    expect(header).toContain(`${SESSION_COOKIE_NAME}=signed-token`);
    expect(header).toContain("HttpOnly");
    expect(header).toContain("SameSite=Lax");
    expect(header).toContain("Secure");
    expect(header).toContain("Path=/");
    expect(header).toContain(`Max-Age=${SESSION_TTL_SECONDS}`);
  });
});
