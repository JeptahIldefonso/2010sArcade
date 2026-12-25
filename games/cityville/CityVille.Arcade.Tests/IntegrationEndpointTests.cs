using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using CityVille.Arcade.Host.Auth;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Extensions.Configuration;
using Xunit;

namespace CityVille.Arcade.Tests;

public sealed class IntegrationEndpointTests : IClassFixture<WebApplicationFactory<Program>>
{
    private const string SecretHex = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    private const string GuestBanner =
        "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

    private readonly WebApplicationFactory<Program> _factory;

    public IntegrationEndpointTests(WebApplicationFactory<Program> factory)
    {
        _factory = factory.WithWebHostBuilder(builder =>
        {
            builder.ConfigureAppConfiguration((_, cfg) =>
            {
                cfg.AddInMemoryCollection(new Dictionary<string, string?>
                {
                    ["APP_SECRET_KEY"] = SecretHex,
                    ["STATIC_ASSETS_BASE_URL"] = "https://cdn.example.invalid/cityville",
                    ["CITYVILLE_ENABLE_TEST_ENDPOINT"] = "1"
                });
            });
        });
    }

    [Fact]
    public async Task Healthz_ReturnsOk()
    {
        using var client = _factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        var res = await client.GetAsync("/healthz");
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        var json = await res.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("ok", json.GetProperty("status").GetString());
        Assert.Equal("cityville", json.GetProperty("game").GetString());
    }

    [Fact]
    public async Task RootAndGateway_RejectUnauthenticatedAndRawUserId()
    {
        using var client = _factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });

        var root = await client.GetAsync("/?user_id=11111111-1111-1111-1111-111111111111");
        Assert.Equal(HttpStatusCode.Unauthorized, root.StatusCode);

        var gw = await client.PostAsJsonAsync("/flashservices/gateway.php?user_id=11111111-1111-1111-1111-111111111111", new
        {
            action = "getCity"
        });
        Assert.Equal(HttpStatusCode.Unauthorized, gw.StatusCode);
    }

    [Fact]
    public async Task GuestFlow_ShowsCautionBannerNormalizesRuffleListAndWritesZeroDbRows()
    {
        using var client = _factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        var guestToken = ArcadeSession.Sign(ArcadeSession.CreateGuest(DateTimeOffset.UtcNow.ToUnixTimeSeconds()), SecretHex);

        using var rootReq = new HttpRequestMessage(HttpMethod.Get, "/");
        rootReq.Headers.Add("Cookie", $"arcade_session={guestToken}");
        var rootRes = await client.SendAsync(rootReq);
        Assert.Equal(HttpStatusCode.OK, rootRes.StatusCode);
        var html = await rootRes.Content.ReadAsStringAsync();
        Assert.Contains(GuestBanner, html);

        using var gwReq = new HttpRequestMessage(HttpMethod.Post, "/flashservices/gateway.php")
        {
            Content = JsonContent.Create(new
            {
                action = "setSeenFlag",
                flag = "guest_flag",
                paramsList = new Dictionary<string, object> { ["0"] = new { ok = true } }
            })
        };
        gwReq.Headers.Add("Cookie", $"arcade_session={guestToken}");
        var gwRes = await client.SendAsync(gwReq);
        Assert.Equal(HttpStatusCode.OK, gwRes.StatusCode);
        var gwJson = await gwRes.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal(JsonValueKind.Array, gwJson.GetProperty("normalizedParams").ValueKind);

        var dbState = await client.GetFromJsonAsync<JsonElement>("/__test__/db-state");
        var saveKeys = dbState.GetProperty("userIds").EnumerateArray().Select(e => e.GetString()).ToList();
        Assert.DoesNotContain(saveKeys, id => id is not null && id.StartsWith("guest_", StringComparison.Ordinal));
    }

    [Fact]
    public async Task UserFlow_EnforcesLeaseFencingAcrossTabs()
    {
        using var client = _factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        var userId = Guid.NewGuid();
        var lease1 = Guid.NewGuid();
        var lease2 = Guid.NewGuid();
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var cookie1 = $"arcade_session={ArcadeSession.Sign(ArcadeSession.CreateUser(userId, lease1, now), SecretHex)}";
        var cookie2 = $"arcade_session={ArcadeSession.Sign(ArcadeSession.CreateUser(userId, lease2, now), SecretHex)}";

        using var tab1Save = new HttpRequestMessage(HttpMethod.Post, "/flashservices/gateway.php")
        {
            Content = JsonContent.Create(new { action = "setSeenFlag", flag = "tab1_ok" })
        };
        tab1Save.Headers.Add("Cookie", cookie1);
        Assert.Equal(HttpStatusCode.OK, (await client.SendAsync(tab1Save)).StatusCode);

        using var tab2Open = new HttpRequestMessage(HttpMethod.Get, "/");
        tab2Open.Headers.Add("Cookie", cookie2);
        Assert.Equal(HttpStatusCode.OK, (await client.SendAsync(tab2Open)).StatusCode);

        using var staleTab1 = new HttpRequestMessage(HttpMethod.Post, "/flashservices/gateway.php")
        {
            Content = JsonContent.Create(new { action = "setSeenFlag", flag = "stale_blocked" })
        };
        staleTab1.Headers.Add("Cookie", cookie1);
        Assert.Equal(HttpStatusCode.Conflict, (await client.SendAsync(staleTab1)).StatusCode);
    }

    [Fact]
    public async Task AssetRoute_RedirectsToR2AndBlocksPathTraversal()
    {
        using var client = _factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });

        var asset = await client.GetAsync("/assets/buildings/bakery.png");
        Assert.Equal(HttpStatusCode.Redirect, asset.StatusCode);
        Assert.Equal("https://cdn.example.invalid/cityville/assets/buildings/bakery.png", asset.Headers.Location?.ToString());

        // TestServer collapses /assets/%2e%2e/secret.txt -> /secret.txt pre-pipeline (404),
        // while Kestrel preserves RawTarget and returns 400. Verify both encoded traversal forms are blocked.
        var collapsedTraversal = await client.GetAsync("/assets/%2e%2e/secret.txt");
        Assert.Contains(collapsedTraversal.StatusCode, new[] { HttpStatusCode.BadRequest, HttpStatusCode.NotFound });

        var doubleEncodedTraversal = await client.GetAsync("/assets/%252e%252e/secret.txt");
        Assert.Equal(HttpStatusCode.BadRequest, doubleEncodedTraversal.StatusCode);

        var backslashTraversal = await client.GetAsync("/assets/buildings%5c..%5csecret.txt");
        Assert.Equal(HttpStatusCode.BadRequest, backslashTraversal.StatusCode);
    }
}
