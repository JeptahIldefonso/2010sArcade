import crypto from "node:crypto";

export const SESSION_COOKIE_NAME = "arcade_session";
export const SESSION_TTL_SECONDS = 60 * 60 * 24; // 24h sliding window

export type UserSessionPayload = {
  mode: "user";
  userId: string;
  leaseId: string;
  exp: number;
};

export type GuestSessionPayload = {
  mode: "guest";
  guestId: string;
  exp: number;
};

export type SessionPayload = UserSessionPayload | GuestSessionPayload;

const HEX_64_REGEX = /^[0-9a-f]{64}$/i;
const GUEST_ID_REGEX = /^guest_[0-9a-f]{24,}$/;
const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function parseSecretKey(secretKeyHex: string): Buffer {
  if (!secretKeyHex || !HEX_64_REGEX.test(secretKeyHex)) {
    throw new Error("APP_SECRET_KEY must be a 64-character hex string (256-bit key)");
  }
  return Buffer.from(secretKeyHex, "hex");
}

function nowSeconds(): number {
  return Math.floor(Date.now() / 1000);
}

export function createUserSession(
  userId: string,
  atSeconds: number = nowSeconds(),
  leaseId: string = crypto.randomUUID(),
): UserSessionPayload {
  return {
    mode: "user",
    userId,
    leaseId,
    exp: atSeconds + SESSION_TTL_SECONDS,
  };
}

export function createGuestSession(
  atSeconds: number = nowSeconds(),
): GuestSessionPayload {
  return {
    mode: "guest",
    guestId: `guest_${crypto.randomBytes(16).toString("hex")}`,
    exp: atSeconds + SESSION_TTL_SECONDS,
  };
}

export function refreshSession(
  payload: SessionPayload,
  atSeconds: number = nowSeconds(),
): SessionPayload {
  return {
    ...payload,
    exp: atSeconds + SESSION_TTL_SECONDS,
  };
}

export function signSessionToken(payload: SessionPayload, secretKeyHex: string): string {
  const key = parseSecretKey(secretKeyHex);
  const encodedPayload = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const signature = crypto
    .createHmac("sha256", key)
    .update(encodedPayload, "utf8")
    .digest("base64url");
  return `${encodedPayload}.${signature}`;
}

export function verifySessionToken(
  token: string,
  secretKeyHex: string,
  atSeconds: number = nowSeconds(),
): SessionPayload | null {
  if (!token || typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 2) return null;
  const [encodedPayload, providedSig] = parts;
  if (!encodedPayload || !providedSig) return null;

  let key: Buffer;
  try {
    key = parseSecretKey(secretKeyHex);
  } catch {
    return null;
  }

  const expectedSig = crypto
    .createHmac("sha256", key)
    .update(encodedPayload, "utf8")
    .digest("base64url");

  const providedBuf = Buffer.from(providedSig, "utf8");
  const expectedBuf = Buffer.from(expectedSig, "utf8");
  if (providedBuf.length !== expectedBuf.length) return null;
  if (!crypto.timingSafeEqual(providedBuf, expectedBuf)) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(Buffer.from(encodedPayload, "base64url").toString("utf8"));
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object") return null;
  const data = parsed as Record<string, unknown>;
  if (typeof data.exp !== "number" || !Number.isFinite(data.exp)) return null;
  if (data.exp < atSeconds) return null;

  if (data.mode === "user") {
    if (typeof data.userId !== "string" || !UUID_REGEX.test(data.userId)) return null;
    if (typeof data.leaseId !== "string" || !UUID_REGEX.test(data.leaseId)) return null;
    return {
      mode: "user",
      userId: data.userId,
      leaseId: data.leaseId,
      exp: data.exp,
    };
  }

  if (data.mode === "guest") {
    if (typeof data.guestId !== "string" || !GUEST_ID_REGEX.test(data.guestId)) return null;
    return {
      mode: "guest",
      guestId: data.guestId,
      exp: data.exp,
    };
  }

  return null;
}

export function buildSessionCookieHeader(
  signedToken: string,
  maxAgeSeconds: number = SESSION_TTL_SECONDS,
): string {
  return [
    `${SESSION_COOKIE_NAME}=${signedToken}`,
    "HttpOnly",
    "SameSite=Lax",
    "Secure",
    "Path=/",
    `Max-Age=${maxAgeSeconds}`,
  ].join("; ");
}

export function buildClearSessionCookieHeader(): string {
  return [
    `${SESSION_COOKIE_NAME}=`,
    "HttpOnly",
    "SameSite=Lax",
    "Secure",
    "Path=/",
    "Max-Age=0",
  ].join("; ");
}
