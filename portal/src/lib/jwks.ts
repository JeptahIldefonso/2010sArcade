import { decodeProtectedHeader, importJWK, jwtVerify, type JWK } from "jose";

type ImportedKey = Awaited<ReturnType<typeof importJWK>>;

export const ALLOWED_ALGORITHMS = ["RS256", "ES256"] as const;
export type AllowedAlgorithm = (typeof ALLOWED_ALGORITHMS)[number];

export type JWKSResponse = {
  keys?: unknown;
};

export type JWKSFetcher = (url: string) => Promise<JWKSResponse>;

export class AuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AuthError";
  }
}

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function defaultJWKSFetcher(url: string): Promise<JWKSResponse> {
  const response = await fetch(url, {
    method: "GET",
    cache: "no-store",
    signal: AbortSignal.timeout(5_000),
  });
  if (!response.ok) {
    throw new AuthError(`JWKS endpoint returned HTTP ${response.status}`);
  }
  const payload = (await response.json()) as unknown;
  if (!payload || typeof payload !== "object") {
    throw new AuthError("JWKS response must be a JSON object");
  }
  return payload as JWKSResponse;
}

export interface JWKSVerifierOptions {
  audience?: string;
  cacheTtlMs?: number;
  fetcher?: JWKSFetcher;
}

/**
 * Verifies Supabase Auth JWTs against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`.
 * Only asymmetric algorithms (RS256, ES256) are accepted; HS256 and `none` are rejected.
 */
export class JWKSVerifier {
  private readonly issuer: string;
  private readonly jwksUrl: string;
  private readonly audience: string;
  private readonly cacheTtlMs: number;
  private readonly fetcher: JWKSFetcher;
  private keysByKid = new Map<string, { key: ImportedKey; alg: AllowedAlgorithm }>();
  private fetchedAtMs: number | null = null;

  constructor(supabaseUrl: string, options: JWKSVerifierOptions = {}) {
    const base = supabaseUrl.replace(/\/+$/, "");
    this.issuer = `${base}/auth/v1`;
    this.jwksUrl = `${this.issuer}/.well-known/jwks.json`;
    this.audience = options.audience ?? "authenticated";
    this.cacheTtlMs = options.cacheTtlMs ?? 300_000;
    this.fetcher = options.fetcher ?? defaultJWKSFetcher;
  }

  private async refreshKeys(): Promise<void> {
    let payload: JWKSResponse;
    try {
      payload = await this.fetcher(this.jwksUrl);
    } catch (err) {
      throw new AuthError(`Failed to fetch JWKS: ${err instanceof Error ? err.message : String(err)}`);
    }

    if (!Array.isArray(payload.keys)) {
      throw new AuthError("JWKS payload missing 'keys' array");
    }

    const nextMap = new Map<string, { key: ImportedKey; alg: AllowedAlgorithm }>();
    for (const raw of payload.keys) {
      if (!raw || typeof raw !== "object") continue;
      const jwk = raw as JWK;
      if (typeof jwk.kid !== "string" || !jwk.kid) continue;

      const alg: AllowedAlgorithm | null =
        jwk.alg === "RS256"
          ? "RS256"
          : jwk.alg === "ES256"
            ? "ES256"
            : jwk.kty === "RSA"
              ? "RS256"
              : jwk.kty === "EC"
                ? "ES256"
                : null;

      if (!alg) continue;
      try {
        const imported = await importJWK(jwk, alg);
        nextMap.set(jwk.kid, { key: imported, alg });
      } catch {
        // Ignore malformed individual JWK entries.
      }
    }

    this.keysByKid = nextMap;
    this.fetchedAtMs = Date.now();
  }

  private async getSigningKey(kid: string): Promise<{ key: ImportedKey; alg: AllowedAlgorithm }> {
    const now = Date.now();
    const expired = this.fetchedAtMs === null || now - this.fetchedAtMs >= this.cacheTtlMs;
    if (expired || !this.keysByKid.has(kid)) {
      await this.refreshKeys();
    }
    const found = this.keysByKid.get(kid);
    if (!found) {
      throw new AuthError(`Unknown signing key id: ${kid}`);
    }
    return found;
  }

  async verify(token: string): Promise<string> {
    if (!token || typeof token !== "string") {
      throw new AuthError("Missing JWT token");
    }

    let header: { alg?: string; kid?: string };
    try {
      header = decodeProtectedHeader(token);
    } catch (err) {
      throw new AuthError(`Malformed JWT header: ${err instanceof Error ? err.message : String(err)}`);
    }

    if (header.alg !== "RS256" && header.alg !== "ES256") {
      throw new AuthError(`Disallowed JWT algorithm: ${String(header.alg)}`);
    }

    if (typeof header.kid !== "string" || !header.kid) {
      throw new AuthError("JWT header missing 'kid'");
    }

    const entry = await this.getSigningKey(header.kid);
    if (entry.alg !== header.alg) {
      throw new AuthError(`JWT algorithm mismatch for kid ${header.kid}`);
    }

    try {
      const { payload } = await jwtVerify(token, entry.key, {
        algorithms: [...ALLOWED_ALGORITHMS],
        issuer: this.issuer,
        audience: this.audience,
        requiredClaims: ["sub", "exp", "aud", "iss"],
      });

      if (typeof payload.sub !== "string" || !UUID_REGEX.test(payload.sub)) {
        throw new AuthError("JWT 'sub' claim is not a valid UUID");
      }

      return payload.sub;
    } catch (err) {
      if (err instanceof AuthError) throw err;
      throw new AuthError(`JWT verification failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  }
}
