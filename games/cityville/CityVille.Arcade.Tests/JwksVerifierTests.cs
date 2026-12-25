using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using CityVille.Arcade.Host.Auth;
using Xunit;

namespace CityVille.Arcade.Tests;

public sealed class JwksVerifierTests
{
    private const string SupabaseUrl = "https://example.supabase.co";
    private const string Issuer = "https://example.supabase.co/auth/v1";
    private static readonly Guid TestUserId = Guid.Parse("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");

    [Fact]
    public async Task VerifyAsync_AcceptsValidRs256Jwt()
    {
        using var rsa = RSA.Create(2048);
        var parameters = rsa.ExportParameters(false);
        var jwksJson = JsonSerializer.Serialize(new
        {
            keys = new[]
            {
                new
                {
                    kty = "RSA",
                    kid = "rsa-1",
                    alg = "RS256",
                    use = "sig",
                    n = Base64Url(parameters.Modulus!),
                    e = Base64Url(parameters.Exponent!)
                }
            }
        });

        var verifier = new JwksVerifier(SupabaseUrl, fetcher: (_, _) => Task.FromResult(jwksJson));
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var jwt = SignRs256(rsa, "rsa-1", TestUserId.ToString("D"), Issuer, "authenticated", now + 300);

        var verified = await verifier.VerifyAsync(jwt);
        Assert.Equal(TestUserId, verified);
    }

    [Fact]
    public async Task VerifyAsync_AcceptsValidEs256Jwt()
    {
        using var ecdsa = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var parameters = ecdsa.ExportParameters(false);
        var jwksJson = JsonSerializer.Serialize(new
        {
            keys = new[]
            {
                new
                {
                    kty = "EC",
                    crv = "P-256",
                    kid = "ec-1",
                    alg = "ES256",
                    use = "sig",
                    x = Base64Url(parameters.Q.X!),
                    y = Base64Url(parameters.Q.Y!)
                }
            }
        });

        var verifier = new JwksVerifier(SupabaseUrl, fetcher: (_, _) => Task.FromResult(jwksJson));
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var jwt = SignEs256(ecdsa, "ec-1", TestUserId.ToString("D"), Issuer, "authenticated", now + 300);

        var verified = await verifier.VerifyAsync(jwt);
        Assert.Equal(TestUserId, verified);
    }

    [Fact]
    public async Task VerifyAsync_RejectsHs256AndNoneAlgorithms()
    {
        var fetcherCalls = 0;
        var verifier = new JwksVerifier(SupabaseUrl, fetcher: (_, _) =>
        {
            fetcherCalls++;
            return Task.FromResult("{\"keys\":[]}");
        });

        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var payload = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new
        {
            sub = TestUserId.ToString("D"),
            iss = Issuer,
            aud = "authenticated",
            exp = now + 300
        }));

        var hsHeader = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { alg = "HS256", typ = "JWT", kid = "k1" }));
        var hsSig = Base64Url(HMACSHA256.HashData(Encoding.UTF8.GetBytes("secret"), Encoding.UTF8.GetBytes($"{hsHeader}.{payload}")));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync($"{hsHeader}.{payload}.{hsSig}"));

        var noneHeader = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { alg = "none", typ = "JWT", kid = "k1" }));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync($"{noneHeader}.{payload}."));

        Assert.Equal(0, fetcherCalls);
    }

    [Fact]
    public async Task VerifyAsync_RejectsExpiredWrongIssuerWrongAudienceAndUnknownKid()
    {
        using var rsa = RSA.Create(2048);
        var p = rsa.ExportParameters(false);
        var jwksJson = JsonSerializer.Serialize(new
        {
            keys = new[]
            {
                new
                {
                    kty = "RSA",
                    kid = "rsa-valid",
                    alg = "RS256",
                    use = "sig",
                    n = Base64Url(p.Modulus!),
                    e = Base64Url(p.Exponent!)
                }
            }
        });
        var verifier = new JwksVerifier(SupabaseUrl, fetcher: (_, _) => Task.FromResult(jwksJson));
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();

        var expired = SignRs256(rsa, "rsa-valid", TestUserId.ToString("D"), Issuer, "authenticated", now - 60);
        var wrongIss = SignRs256(rsa, "rsa-valid", TestUserId.ToString("D"), "https://evil.example/auth/v1", "authenticated", now + 300);
        var wrongAud = SignRs256(rsa, "rsa-valid", TestUserId.ToString("D"), Issuer, "anon", now + 300);
        var badKid = SignRs256(rsa, "rsa-missing", TestUserId.ToString("D"), Issuer, "authenticated", now + 300);
        var badSub = SignRs256(rsa, "rsa-valid", "guest_1234", Issuer, "authenticated", now + 300);

        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync(expired));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync(wrongIss));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync(wrongAud));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync(badKid));
        await Assert.ThrowsAsync<ArcadeAuthException>(() => verifier.VerifyAsync(badSub));
    }

    private static string SignRs256(RSA rsa, string kid, string sub, string iss, string aud, long exp)
    {
        var header = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { alg = "RS256", typ = "JWT", kid }));
        var payload = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { sub, iss, aud, exp }));
        var signingInput = $"{header}.{payload}";
        var sig = rsa.SignData(Encoding.UTF8.GetBytes(signingInput), HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        return $"{signingInput}.{Base64Url(sig)}";
    }

    private static string SignEs256(ECDsa ecdsa, string kid, string sub, string iss, string aud, long exp)
    {
        var header = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { alg = "ES256", typ = "JWT", kid }));
        var payload = Base64Url(JsonSerializer.SerializeToUtf8Bytes(new { sub, iss, aud, exp }));
        var signingInput = $"{header}.{payload}";
        var sig = ecdsa.SignData(Encoding.UTF8.GetBytes(signingInput), HashAlgorithmName.SHA256, DSASignatureFormat.IeeeP1363FixedFieldConcatenation);
        return $"{signingInput}.{Base64Url(sig)}";
    }

    private static string Base64Url(byte[] bytes) =>
        Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
