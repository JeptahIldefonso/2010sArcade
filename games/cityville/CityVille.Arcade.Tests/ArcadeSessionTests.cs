using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using CityVille.Arcade.Host.Auth;
using Xunit;

namespace CityVille.Arcade.Tests;

public sealed class ArcadeSessionTests
{
    private const string SecretHex = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    private static readonly Guid TestUserId = Guid.Parse("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");
    private static readonly Guid TestLeaseId = Guid.Parse("11111111-2222-3333-4444-555555555555");

    [Fact]
    public void SignAndVerify_UserSession_RoundTrips()
    {
        var now = 1_800_000_000L;
        var payload = ArcadeSession.CreateUser(TestUserId, TestLeaseId, now);
        var token = ArcadeSession.Sign(payload, SecretHex);

        var verified = ArcadeSession.Verify(token, SecretHex, now + 60);
        Assert.NotNull(verified);
        Assert.Equal("user", verified.Mode);
        Assert.Equal(TestUserId, verified.UserId);
        Assert.Equal(TestLeaseId, verified.LeaseId);
        Assert.Null(verified.GuestId);
    }

    [Fact]
    public void Verify_AcceptsTypeScriptPortalTokenFormat()
    {
        var exp = 1_800_003_600L;
        var json = JsonSerializer.Serialize(new
        {
            mode = "user",
            userId = TestUserId.ToString("D"),
            leaseId = TestLeaseId.ToString("D"),
            exp
        });
        var encoded = Base64UrlEncode(Encoding.UTF8.GetBytes(json));
        var key = Convert.FromHexString(SecretHex);
        var sig = Base64UrlEncode(HMACSHA256.HashData(key, Encoding.UTF8.GetBytes(encoded)));
        var token = $"{encoded}.{sig}";

        var verified = ArcadeSession.Verify(token, SecretHex, exp - 10);
        Assert.NotNull(verified);
        Assert.Equal("user", verified.Mode);
        Assert.Equal(TestUserId, verified.UserId);
        Assert.Equal(TestLeaseId, verified.LeaseId);
    }

    [Fact]
    public void SignAndVerify_GuestSession_RoundTripsAndRejectsBadPrefix()
    {
        var now = 1_800_000_000L;
        var guest = ArcadeSession.CreateGuest(now);
        Assert.StartsWith("guest_", guest.GuestId);
        var token = ArcadeSession.Sign(guest, SecretHex);

        var verified = ArcadeSession.Verify(token, SecretHex, now + 5);
        Assert.NotNull(verified);
        Assert.Equal("guest", verified.Mode);
        Assert.Equal(guest.GuestId, verified.GuestId);
        Assert.Null(verified.UserId);

        var forgedJson = JsonSerializer.Serialize(new { mode = "guest", guestId = "not_a_guest", exp = now + 600 });
        var encoded = Base64UrlEncode(Encoding.UTF8.GetBytes(forgedJson));
        var sig = Base64UrlEncode(HMACSHA256.HashData(Convert.FromHexString(SecretHex), Encoding.UTF8.GetBytes(encoded)));
        Assert.Null(ArcadeSession.Verify($"{encoded}.{sig}", SecretHex, now));
    }

    [Theory]
    [InlineData("tampered")]
    [InlineData("bad.token.parts")]
    [InlineData("")]
    public void Verify_RejectsMalformedTokens(string token)
    {
        Assert.Null(ArcadeSession.Verify(token, SecretHex, 1_800_000_000L));
    }

    [Fact]
    public void Verify_RejectsExpiredAndWrongSecret()
    {
        var now = 1_800_000_000L;
        var token = ArcadeSession.Sign(ArcadeSession.CreateUser(TestUserId, TestLeaseId, now), SecretHex);
        var otherSecret = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210";

        Assert.Null(ArcadeSession.Verify(token, SecretHex, now + ArcadeSession.TtlSeconds + 1));
        Assert.Null(ArcadeSession.Verify(token, otherSecret, now));
    }

    [Fact]
    public void Verify_RejectsTamperedSignature()
    {
        var now = 1_800_000_000L;
        var token = ArcadeSession.Sign(ArcadeSession.CreateGuest(now), SecretHex);
        var parts = token.Split('.');
        var flippedChar = parts[1][0] == 'a' ? 'b' : 'a';
        var tampered = $"{parts[0]}.{flippedChar}{parts[1][1..]}";

        Assert.Null(ArcadeSession.Verify(tampered, SecretHex, now));
    }

    [Fact]
    public void BuildCookieHeader_SetsSecurityAttributes()
    {
        var header = ArcadeSession.BuildCookieHeader("abc.def");
        Assert.Contains("arcade_session=abc.def", header);
        Assert.Contains("HttpOnly", header);
        Assert.Contains("SameSite=Lax", header);
        Assert.Contains("Secure", header);
        Assert.Contains("Path=/", header);
    }

    private static string Base64UrlEncode(byte[] bytes) =>
        Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
