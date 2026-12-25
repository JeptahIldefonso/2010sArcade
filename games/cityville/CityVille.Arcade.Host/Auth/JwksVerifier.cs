using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace CityVille.Arcade.Host.Auth;

public sealed class ArcadeAuthException(string message) : Exception(message);

/// <summary>
/// Asymmetric-only (RS256, ES256) JWKS verifier for Supabase Auth JWTs.
/// Symmetric HS256 and `none` tokens are always rejected before fetching JWKS.
/// </summary>
public sealed class JwksVerifier
{
    private static readonly HashSet<string> AllowedAlgorithms = new(StringComparer.Ordinal) { "RS256", "ES256" };
    private static readonly HttpClient SharedHttpClient = new() { Timeout = TimeSpan.FromSeconds(5) };

    private readonly string _issuer;
    private readonly string _jwksUrl;
    private readonly string _audience;
    private readonly TimeSpan _cacheTtl;
    private readonly TimeSpan _minRefreshCooldown;
    private readonly Func<string, CancellationToken, Task<string>> _fetcher;
    private readonly SemaphoreSlim _refreshLock = new(1, 1);

    private Dictionary<string, JwkEntry> _keysByKid = new(StringComparer.Ordinal);
    private DateTimeOffset? _fetchedAt;
    private DateTimeOffset? _lastForcedRefreshAt;

    public JwksVerifier(
        string supabaseUrl,
        string audience = "authenticated",
        TimeSpan? cacheTtl = null,
        TimeSpan? minRefreshCooldown = null,
        Func<string, CancellationToken, Task<string>>? fetcher = null)
    {
        var trimmed = supabaseUrl.TrimEnd('/');
        _issuer = $"{trimmed}/auth/v1";
        _jwksUrl = $"{_issuer}/.well-known/jwks.json";
        _audience = audience;
        _cacheTtl = cacheTtl ?? TimeSpan.FromMinutes(5);
        _minRefreshCooldown = minRefreshCooldown ?? TimeSpan.FromSeconds(30);
        _fetcher = fetcher ?? DefaultFetchAsync;
    }

    public async Task<Guid> VerifyAsync(string token, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(token))
            throw new ArcadeAuthException("JWT must not be empty.");

        var parts = token.Split('.');
        if (parts.Length != 3 || string.IsNullOrEmpty(parts[0]) || string.IsNullOrEmpty(parts[1]) || string.IsNullOrEmpty(parts[2]))
            throw new ArcadeAuthException("Malformed JWT structure.");

        string alg;
        string kid;
        try
        {
            using var headerDoc = JsonDocument.Parse(Base64UrlDecode(parts[0]));
            var header = headerDoc.RootElement;
            if (!header.TryGetProperty("alg", out var algEl) || algEl.ValueKind != JsonValueKind.String)
                throw new ArcadeAuthException("JWT header missing 'alg'.");

            alg = algEl.GetString() ?? string.Empty;
            if (!AllowedAlgorithms.Contains(alg))
                throw new ArcadeAuthException($"Disallowed JWT algorithm: '{alg}'.");

            if (!header.TryGetProperty("kid", out var kidEl) || kidEl.ValueKind != JsonValueKind.String)
                throw new ArcadeAuthException("JWT header missing 'kid'.");

            kid = kidEl.GetString() ?? string.Empty;
            if (string.IsNullOrEmpty(kid))
                throw new ArcadeAuthException("JWT header 'kid' must not be empty.");
        }
        catch (ArcadeAuthException)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw new ArcadeAuthException($"Malformed JWT header: {ex.Message}");
        }

        var key = await GetKeyAsync(kid, alg, ct);
        var signingInput = Encoding.UTF8.GetBytes($"{parts[0]}.{parts[1]}");
        byte[] signature;
        try
        {
            signature = Base64UrlDecode(parts[2]);
        }
        catch (Exception ex)
        {
            throw new ArcadeAuthException($"Malformed JWT signature: {ex.Message}");
        }

        var verified = alg switch
        {
            "RS256" => VerifyRs256(key, signingInput, signature),
            "ES256" => VerifyEs256(key, signingInput, signature),
            _ => false
        };

        if (!verified)
            throw new ArcadeAuthException("JWT signature verification failed.");

        try
        {
            using var payloadDoc = JsonDocument.Parse(Base64UrlDecode(parts[1]));
            var claims = payloadDoc.RootElement;

            if (!claims.TryGetProperty("exp", out var expEl) || expEl.ValueKind != JsonValueKind.Number || !expEl.TryGetInt64(out var exp))
                throw new ArcadeAuthException("JWT missing numeric 'exp' claim.");
            if (exp <= DateTimeOffset.UtcNow.ToUnixTimeSeconds())
                throw new ArcadeAuthException("JWT has expired.");

            if (!claims.TryGetProperty("iss", out var issEl) || issEl.ValueKind != JsonValueKind.String || issEl.GetString() != _issuer)
                throw new ArcadeAuthException("JWT issuer mismatch.");

            if (!claims.TryGetProperty("aud", out var audEl) || !AudienceMatches(audEl, _audience))
                throw new ArcadeAuthException("JWT audience mismatch.");

            if (!claims.TryGetProperty("sub", out var subEl) || subEl.ValueKind != JsonValueKind.String)
                throw new ArcadeAuthException("JWT missing 'sub' claim.");

            var sub = subEl.GetString();
            if (!Guid.TryParse(sub, out var userId))
                throw new ArcadeAuthException($"JWT 'sub' claim is not a valid UUID: '{sub}'.");

            return userId;
        }
        catch (ArcadeAuthException)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw new ArcadeAuthException($"Malformed JWT payload: {ex.Message}");
        }
    }

    private async Task<JwkEntry> GetKeyAsync(string kid, string alg, CancellationToken ct)
    {
        var now = DateTimeOffset.UtcNow;
        var cacheExpired = _fetchedAt is null || (now - _fetchedAt.Value) >= _cacheTtl;
        var missingKey = !_keysByKid.ContainsKey(kid);
        var cooldownElapsed = _lastForcedRefreshAt is null || (now - _lastForcedRefreshAt.Value) >= _minRefreshCooldown;

        if (cacheExpired || (missingKey && cooldownElapsed))
        {
            await _refreshLock.WaitAsync(ct);
            try
            {
                now = DateTimeOffset.UtcNow;
                cacheExpired = _fetchedAt is null || (now - _fetchedAt.Value) >= _cacheTtl;
                missingKey = !_keysByKid.ContainsKey(kid);
                cooldownElapsed = _lastForcedRefreshAt is null || (now - _lastForcedRefreshAt.Value) >= _minRefreshCooldown;
                if (cacheExpired || (missingKey && cooldownElapsed))
                {
                    if (!cacheExpired && missingKey)
                        _lastForcedRefreshAt = now;
                    await RefreshAsync(ct);
                }
            }
            finally
            {
                _refreshLock.Release();
            }
        }

        if (!_keysByKid.TryGetValue(kid, out var entry))
            throw new ArcadeAuthException($"Unknown signing key id: '{kid}'.");

        if (entry.Alg is not null && !string.Equals(entry.Alg, alg, StringComparison.Ordinal))
            throw new ArcadeAuthException($"Signing key algorithm mismatch for '{kid}'.");

        return entry;
    }

    private async Task RefreshAsync(CancellationToken ct)
    {
        string raw;
        try
        {
            raw = await _fetcher(_jwksUrl, ct);
        }
        catch (Exception ex)
        {
            throw new ArcadeAuthException($"Failed to fetch JWKS: {ex.Message}");
        }

        Dictionary<string, JwkEntry> parsed;
        try
        {
            using var doc = JsonDocument.Parse(raw);
            if (!doc.RootElement.TryGetProperty("keys", out var keysEl) || keysEl.ValueKind != JsonValueKind.Array)
                throw new ArcadeAuthException("JWKS payload missing 'keys' array.");

            parsed = new Dictionary<string, JwkEntry>(StringComparer.Ordinal);
            foreach (var item in keysEl.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.Object)
                    continue;
                if (item.TryGetProperty("use", out var useEl) && useEl.ValueKind == JsonValueKind.String &&
                    !string.Equals(useEl.GetString(), "sig", StringComparison.Ordinal))
                    continue;
                if (!item.TryGetProperty("kid", out var kidEl) || kidEl.ValueKind != JsonValueKind.String)
                    continue;
                if (!item.TryGetProperty("kty", out var ktyEl) || ktyEl.ValueKind != JsonValueKind.String)
                    continue;

                var kid = kidEl.GetString()!;
                var kty = ktyEl.GetString()!;
                var keyAlg = item.TryGetProperty("alg", out var algEl) && algEl.ValueKind == JsonValueKind.String
                    ? algEl.GetString()
                    : null;

                if (kty == "RSA" &&
                    item.TryGetProperty("n", out var nEl) && nEl.ValueKind == JsonValueKind.String &&
                    item.TryGetProperty("e", out var eEl) && eEl.ValueKind == JsonValueKind.String)
                {
                    parsed[kid] = new JwkEntry("RSA", keyAlg, Base64UrlDecode(nEl.GetString()!), Base64UrlDecode(eEl.GetString()!), null, null);
                }
                else if (kty == "EC" &&
                         item.TryGetProperty("crv", out var crvEl) && crvEl.ValueKind == JsonValueKind.String &&
                         string.Equals(crvEl.GetString(), "P-256", StringComparison.Ordinal) &&
                         item.TryGetProperty("x", out var xEl) && xEl.ValueKind == JsonValueKind.String &&
                         item.TryGetProperty("y", out var yEl) && yEl.ValueKind == JsonValueKind.String)
                {
                    parsed[kid] = new JwkEntry("EC", keyAlg, null, null, Base64UrlDecode(xEl.GetString()!), Base64UrlDecode(yEl.GetString()!));
                }
            }
        }
        catch (ArcadeAuthException)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw new ArcadeAuthException($"Malformed JWKS document: {ex.Message}");
        }

        _keysByKid = parsed;
        _fetchedAt = DateTimeOffset.UtcNow;
    }

    private static bool VerifyRs256(JwkEntry key, byte[] input, byte[] signature)
    {
        if (key.Kty != "RSA" || key.Modulus is null || key.Exponent is null)
            return false;

        using var rsa = RSA.Create();
        rsa.ImportParameters(new RSAParameters { Modulus = key.Modulus, Exponent = key.Exponent });
        return rsa.VerifyData(input, signature, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
    }

    private static bool VerifyEs256(JwkEntry key, byte[] input, byte[] signature)
    {
        if (key.Kty != "EC" || key.X is null || key.Y is null)
            return false;

        using var ecdsa = ECDsa.Create();
        ecdsa.ImportParameters(new ECParameters
        {
            Curve = ECCurve.NamedCurves.nistP256,
            Q = new ECPoint { X = key.X, Y = key.Y }
        });
        return ecdsa.VerifyData(input, signature, HashAlgorithmName.SHA256, DSASignatureFormat.IeeeP1363FixedFieldConcatenation);
    }

    private static bool AudienceMatches(JsonElement audEl, string expected)
    {
        if (audEl.ValueKind == JsonValueKind.String)
            return audEl.GetString() == expected;
        if (audEl.ValueKind == JsonValueKind.Array)
            return audEl.EnumerateArray().Any(e => e.ValueKind == JsonValueKind.String && e.GetString() == expected);
        return false;
    }

    private static Task<string> DefaultFetchAsync(string url, CancellationToken ct) =>
        SharedHttpClient.GetStringAsync(url, ct);

    private static byte[] Base64UrlDecode(string value)
    {
        var padded = value.Replace('-', '+').Replace('_', '/');
        padded = (padded.Length % 4) switch
        {
            2 => padded + "==",
            3 => padded + "=",
            0 => padded,
            _ => throw new FormatException("Invalid base64url length.")
        };
        return Convert.FromBase64String(padded);
    }

    private sealed record JwkEntry(string Kty, string? Alg, byte[]? Modulus, byte[]? Exponent, byte[]? X, byte[]? Y);
}
