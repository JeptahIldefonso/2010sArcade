using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace CityVille.Arcade.Host.Auth;

public sealed record ArcadeSessionPayload(
    string Mode,
    Guid? UserId,
    Guid? LeaseId,
    string? GuestId,
    long Exp);

public static partial class ArcadeSession
{
    public const string CookieName = "arcade_session";
    public const long TtlSeconds = 60 * 60 * 24;

    [GeneratedRegex("^[0-9a-f]{64}$", RegexOptions.IgnoreCase)]
    private static partial Regex Hex64Regex();

    [GeneratedRegex("^guest_[0-9a-f]{24,}$")]
    private static partial Regex GuestIdRegex();

    public static ArcadeSessionPayload CreateUser(Guid userId, Guid leaseId, long? atSeconds = null)
    {
        var now = atSeconds ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        return new ArcadeSessionPayload("user", userId, leaseId, null, now + TtlSeconds);
    }

    public static ArcadeSessionPayload CreateGuest(long? atSeconds = null)
    {
        var now = atSeconds ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var randomHex = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16));
        return new ArcadeSessionPayload("guest", null, null, $"guest_{randomHex}", now + TtlSeconds);
    }

    public static ArcadeSessionPayload Refresh(ArcadeSessionPayload payload, long? atSeconds = null)
    {
        var now = atSeconds ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        return payload with { Exp = now + TtlSeconds };
    }

    public static string Sign(ArcadeSessionPayload payload, string secretKeyHex)
    {
        var key = ParseSecretKey(secretKeyHex);
        var jsonBytes = payload.Mode == "user"
            ? JsonSerializer.SerializeToUtf8Bytes(new
            {
                mode = "user",
                userId = payload.UserId?.ToString("D"),
                leaseId = payload.LeaseId?.ToString("D"),
                exp = payload.Exp
            })
            : JsonSerializer.SerializeToUtf8Bytes(new
            {
                mode = "guest",
                guestId = payload.GuestId,
                exp = payload.Exp
            });

        var encodedPayload = Base64UrlEncode(jsonBytes);
        var signature = HMACSHA256.HashData(key, Encoding.UTF8.GetBytes(encodedPayload));
        return $"{encodedPayload}.{Base64UrlEncode(signature)}";
    }

    public static ArcadeSessionPayload? Verify(string? token, string secretKeyHex, long? atSeconds = null)
    {
        if (string.IsNullOrEmpty(token))
            return null;

        var parts = token.Split('.');
        if (parts.Length != 2 || string.IsNullOrEmpty(parts[0]) || string.IsNullOrEmpty(parts[1]))
            return null;

        byte[] key;
        try
        {
            key = ParseSecretKey(secretKeyHex);
        }
        catch
        {
            return null;
        }

        var expectedSig = Encoding.UTF8.GetBytes(Base64UrlEncode(HMACSHA256.HashData(key, Encoding.UTF8.GetBytes(parts[0]))));
        var providedSig = Encoding.UTF8.GetBytes(parts[1]);
        if (expectedSig.Length != providedSig.Length || !CryptographicOperations.FixedTimeEquals(expectedSig, providedSig))
            return null;

        byte[] payloadBytes;
        try
        {
            payloadBytes = Base64UrlDecode(parts[0]);
        }
        catch
        {
            return null;
        }

        try
        {
            using var doc = JsonDocument.Parse(payloadBytes);
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object)
                return null;

            if (!root.TryGetProperty("exp", out var expEl) || expEl.ValueKind != JsonValueKind.Number || !expEl.TryGetInt64(out var exp))
                return null;

            var now = atSeconds ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            if (exp < now)
                return null;

            if (!root.TryGetProperty("mode", out var modeEl) || modeEl.ValueKind != JsonValueKind.String)
                return null;

            var mode = modeEl.GetString();
            if (mode == "user")
            {
                if (!root.TryGetProperty("userId", out var uidEl) || uidEl.ValueKind != JsonValueKind.String)
                    return null;
                if (!root.TryGetProperty("leaseId", out var leaseEl) || leaseEl.ValueKind != JsonValueKind.String)
                    return null;
                if (!Guid.TryParse(uidEl.GetString(), out var userId) || !Guid.TryParse(leaseEl.GetString(), out var leaseId))
                    return null;

                return new ArcadeSessionPayload("user", userId, leaseId, null, exp);
            }

            if (mode == "guest")
            {
                if (!root.TryGetProperty("guestId", out var guestEl) || guestEl.ValueKind != JsonValueKind.String)
                    return null;
                var guestId = guestEl.GetString();
                if (guestId is null || !GuestIdRegex().IsMatch(guestId))
                    return null;

                return new ArcadeSessionPayload("guest", null, null, guestId, exp);
            }

            return null;
        }
        catch
        {
            return null;
        }
    }

    public static string BuildCookieHeader(string signedToken, long maxAgeSeconds = TtlSeconds) =>
        $"{CookieName}={signedToken}; HttpOnly; SameSite=Lax; Secure; Path=/; Max-Age={maxAgeSeconds}";

    private static byte[] ParseSecretKey(string secretKeyHex)
    {
        if (string.IsNullOrWhiteSpace(secretKeyHex) || !Hex64Regex().IsMatch(secretKeyHex))
            throw new ArgumentException("APP_SECRET_KEY must be a 64-character hex string (256-bit key).", nameof(secretKeyHex));

        return Convert.FromHexString(secretKeyHex);
    }

    private static string Base64UrlEncode(byte[] bytes) =>
        Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');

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
}
