using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;
using CityVille.Arcade.Host.Amf;
using CityVille.Arcade.Host.Auth;
using CityVille.Arcade.Host.Persistence;
using Microsoft.EntityFrameworkCore;
using Npgsql;

if (args.Contains("--healthcheck", StringComparer.Ordinal))
{
    var hcPort = Environment.GetEnvironmentVariable("PORT") ?? "5059";
    try
    {
        using var hcClient = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        var hcRes = await hcClient.GetAsync($"http://127.0.0.1:{hcPort}/healthz");
        return hcRes.IsSuccessStatusCode ? 0 : 1;
    }
    catch
    {
        return 1;
    }
}

var builder = WebApplication.CreateBuilder(args);

var host = builder.Configuration["HOST"] ?? "0.0.0.0";
var port = builder.Configuration["PORT"] ?? "5059";
if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("ASPNETCORE_URLS")))
{
    builder.WebHost.UseUrls($"http://{host}:{port}");
}

var databaseUrl = builder.Configuration["DATABASE_URL"];
if (!string.IsNullOrWhiteSpace(databaseUrl))
{
    builder.Services.AddDbContextFactory<CityVilleDbContext>(options =>
        options.UseNpgsql(ToNpgsqlConnectionString(databaseUrl)));
    builder.Services.AddSingleton<IUserCityVilleStore, PostgresCityVilleStore>();
}
else
{
    builder.Services.AddSingleton<IUserCityVilleStore, InMemoryUserCityVilleStore>();
}

var guestTtlSeconds = int.TryParse(builder.Configuration["GUEST_SESSION_TTL_SECONDS"], out var parsedTtl)
    ? parsedTtl
    : 1800;
var maxGuests = int.TryParse(builder.Configuration["MAX_GUEST_SESSIONS"], out var parsedMax)
    ? parsedMax
    : 512;

builder.Services.AddSingleton(new GuestInMemoryStore(TimeSpan.FromSeconds(guestTtlSeconds), maxGuests));

var app = builder.Build();

const long MaxGatewayBodyBytes = 1024 * 1024;
var validFlagRegex = new Regex("^[a-zA-Z0-9_.:-]{1,64}$", RegexOptions.Compiled);

app.Use(async (ctx, next) =>
{
    var rawTarget = ctx.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpRequestFeature>()?.RawTarget;
    if (string.IsNullOrWhiteSpace(rawTarget))
        rawTarget = ctx.Request.Path.Value ?? string.Empty;
    var pathOnly = rawTarget.Split('?', 2)[0];
    var decodedPrefix = SafeFullyUnescape(pathOnly);
    if ((pathOnly.StartsWith("/assets/", StringComparison.OrdinalIgnoreCase) ||
         decodedPrefix is null ||
         decodedPrefix.StartsWith("/assets/", StringComparison.OrdinalIgnoreCase)) &&
        HasTraversal(pathOnly))
    {
        ctx.Response.StatusCode = StatusCodes.Status400BadRequest;
        await ctx.Response.WriteAsJsonAsync(new { error = "Invalid asset path." });
        return;
    }
    await next();
});

const string GuestBannerText =
    "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

app.MapGet("/healthz", () => Results.Ok(new
{
    status = "ok",
    game = "cityville",
    runtime = "dotnet-10"
}));

app.MapGet("/", async (HttpContext ctx, IConfiguration cfg, IUserCityVilleStore userStore, GuestInMemoryStore guestStore) =>
{
    var secretHex = cfg["APP_SECRET_KEY"] ?? string.Empty;
    var session = VerifyRequestSession(ctx, secretHex);
    if (session is null)
        return Results.Unauthorized();

    CityVillePlayerState state;
    if (session.Mode == "guest" && session.GuestId is not null)
    {
        state = await guestStore.GetOrCreateAsync(session.GuestId);
    }
    else if (session.Mode == "user" && session.UserId is Guid uid && session.LeaseId is Guid lid)
    {
        await userStore.ClaimLeaseAsync(uid, lid, ctx.RequestAborted);
        state = await userStore.GetOrCreateAsync(uid, lid, ctx.RequestAborted);
    }
    else
    {
        return Results.Unauthorized();
    }

    var refreshed = ArcadeSession.Sign(ArcadeSession.Refresh(session), secretHex);
    ctx.Response.Headers.Append("Set-Cookie", ArcadeSession.BuildCookieHeader(refreshed));
    ctx.Response.Headers.CacheControl = "no-store";

    var ruffleUrl = WebUtility.HtmlEncode(cfg["RUFFLE_JS_URL"] ?? "https://unpkg.com/@ruffle-rs/ruffle/ruffle.js");
    var isGuest = session.Mode == "guest";
    var bannerHtml = isGuest
        ? $"<div id=\"guest-caution-banner\" role=\"status\" aria-live=\"polite\" style=\"width:960px;margin:12px auto 0;padding:8px 12px;background:#eae5d8;border:1px solid #b5aa8e;color:#272622;font-size:13px;\">{GuestBannerText}</div>"
        : string.Empty;
    var label = isGuest
        ? "Playing as <b>Guest</b> (ephemeral)"
        : $"Playing as <b>{WebUtility.HtmlEncode(state.Username)}</b>";

    var html = $$"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="utf-8" />
          <title>CityVille — 2010s Arcade</title>
          <script src="{{ruffleUrl}}"></script>
        </head>
        <body style="margin:0;background:#161615;color:#f5f3ed;font-family:'IBM Plex Sans',system-ui,sans-serif;text-align:center;">
          {{bannerHtml}}
          <div style="width:960px;margin:10px auto;font-size:13px;color:#b7b5ae;">
            {{label}} · Level {{state.Level}} · Gold {{state.Gold}}
          </div>
          <div id="ruffle-container" style="width:960px;height:600px;margin:0 auto;border:1px solid #3a3935;background:#1f1f1d;display:flex;align-items:center;justify-content:center;color:#b7b5ae;font-size:13px;">
            CityVille .NET 10 runtime ready. Upload Game_rev2013.swf &amp; Zynga assets to R2 (STATIC_ASSETS_BASE_URL). Upstream Ruffle #22848 UI offset remains open.
          </div>
        </body>
        </html>
        """;

    return Results.Content(html, "text/html; charset=utf-8");
});

static IResult HandleGatewayAction(HttpContext ctx, string action, string? flag, object? normalizedParams, ArcadeSessionPayload session, CityVillePlayerState state) =>
    Results.Ok(new
    {
        ok = true,
        action,
        flag,
        mode = session.Mode,
        normalizedParams,
        city = new
        {
            username = state.Username,
            level = state.Level,
            gold = state.Gold,
            cash = state.Cash,
            energy = state.Energy,
            seenFlags = state.SeenFlags.OrderBy(f => f).ToList()
        }
    });

async Task<IResult> GatewayHandler(HttpContext ctx, IConfiguration cfg, IUserCityVilleStore userStore, GuestInMemoryStore guestStore)
{
    var secretHex = cfg["APP_SECRET_KEY"] ?? string.Empty;
    var session = VerifyRequestSession(ctx, secretHex);
    if (session is null)
        return Results.Unauthorized();

    string action = "getCity";
    string? flag = null;
    object? normalizedParams = null;

    if (ctx.Request.ContentLength is > MaxGatewayBodyBytes)
        return Results.StatusCode(StatusCodes.Status413PayloadTooLarge);

    if (ctx.Request.ContentLength is null or > 0)
    {
        try
        {
            using var doc = await JsonDocument.ParseAsync(ctx.Request.Body, cancellationToken: ctx.RequestAborted);
            var root = doc.RootElement;
            if (root.ValueKind == JsonValueKind.Object)
            {
                if (root.TryGetProperty("action", out var actionEl) && actionEl.ValueKind == JsonValueKind.String)
                    action = actionEl.GetString() ?? "getCity";
                if (root.TryGetProperty("flag", out var flagEl) && flagEl.ValueKind == JsonValueKind.String)
                    flag = flagEl.GetString();
                if (root.TryGetProperty("paramsList", out var paramsEl))
                    normalizedParams = AmfConverterShim.NormalizeJsonElement(paramsEl);
            }
        }
        catch (Exception ex) when (ex is JsonException or ArgumentException or InvalidOperationException)
        {
            return Results.BadRequest(new { error = "Invalid gateway payload." });
        }
    }

    if (flag is not null && !validFlagRegex.IsMatch(flag))
        return Results.BadRequest(new { error = "Invalid flag key." });

    CityVillePlayerState state;
    if (session.Mode == "guest" && session.GuestId is not null)
    {
        state = await guestStore.GetOrCreateAsync(session.GuestId);
        if (action == "setSeenFlag" && flag is not null)
        {
            if (state.SeenFlags.Count < GuestInMemoryStore.MaxSeenFlags)
            {
                state.SeenFlags.Add(flag);
                await guestStore.SaveAsync(session.GuestId, state);
            }
        }
    }
    else if (session.Mode == "user" && session.UserId is Guid uid && session.LeaseId is Guid lid)
    {
        state = await userStore.GetOrCreateAsync(uid, lid, ctx.RequestAborted);
        if (action == "setSeenFlag" && flag is not null)
        {
            if (state.SeenFlags.Count < PostgresCityVilleStore.MaxSeenFlags)
                state.SeenFlags.Add(flag);
            try
            {
                await userStore.SaveAsync(uid, lid, state, ctx.RequestAborted);
            }
            catch (LeaseConflictException)
            {
                return Results.Conflict(new { error = "Session lease conflict. Reload the game in a single tab." });
            }
        }
    }
    else
    {
        return Results.Unauthorized();
    }

    var refreshed = ArcadeSession.Sign(ArcadeSession.Refresh(session), secretHex);
    ctx.Response.Headers.Append("Set-Cookie", ArcadeSession.BuildCookieHeader(refreshed));
    ctx.Response.Headers.CacheControl = "no-store";
    return HandleGatewayAction(ctx, action, flag, normalizedParams, session, state);
}

app.MapPost("/flashservices/gateway.php", GatewayHandler);
app.MapPost("/gateway.php", GatewayHandler);

app.MapGet("/assets/{*assetPath}", (HttpContext ctx, string assetPath, IConfiguration cfg) =>
{
    var requestPath = ctx.Request.Path.Value ?? string.Empty;
    if (HasTraversal(requestPath) || HasTraversal(assetPath) || HasControlOrDelimiter(assetPath))
        return Results.BadRequest(new { error = "Invalid asset path." });

    var baseUrl = cfg["STATIC_ASSETS_BASE_URL"]?.TrimEnd('/');
    if (string.IsNullOrWhiteSpace(baseUrl) ||
        !Uri.TryCreate(baseUrl, UriKind.Absolute, out var baseUri) ||
        (baseUri.Scheme != Uri.UriSchemeHttps && !(baseUri.Scheme == Uri.UriSchemeHttp && baseUri.IsLoopback)))
    {
        return Results.NotFound(new { error = "STATIC_ASSETS_BASE_URL is not configured." });
    }

    var escapedSegments = assetPath
        .Split('/', StringSplitOptions.RemoveEmptyEntries)
        .Select(Uri.EscapeDataString);
    return Results.Redirect($"{baseUrl}/assets/{string.Join('/', escapedSegments)}", permanent: false);
});

app.MapGet("/__test__/db-state", (HttpContext ctx, IConfiguration cfg, IUserCityVilleStore userStore) =>
{
    if (cfg["CITYVILLE_ENABLE_TEST_ENDPOINT"] != "1")
        return Results.NotFound();

    var remoteIp = ctx.Connection.RemoteIpAddress;
    if (remoteIp is not null && !IPAddress.IsLoopback(remoteIp))
        return Results.NotFound();

    return Results.Ok(userStore.DebugSnapshot());
});

app.Run();
return 0;

static ArcadeSessionPayload? VerifyRequestSession(HttpContext ctx, string secretHex)
{
    if (!ctx.Request.Cookies.TryGetValue(ArcadeSession.CookieName, out var token))
        return null;
    return ArcadeSession.Verify(token, secretHex);
}

static string? SafeFullyUnescape(string path)
{
    var current = path;
    for (var pass = 0; pass < 6; pass++)
    {
        var next = Uri.UnescapeDataString(current);
        if (string.Equals(next, current, StringComparison.Ordinal))
            return current;
        current = next;
    }
    return null;
}

static bool HasControlOrDelimiter(string path) =>
    path.Any(ch => char.IsControl(ch) || ch is '?' or '#' or '\\');

static bool HasTraversal(string path)
{
    if (string.IsNullOrEmpty(path))
        return false;

    var current = path;
    for (var pass = 0; pass < 6; pass++)
    {
        if (HasControlOrDelimiter(current))
            return true;

        var segments = current.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Any(seg => seg is "." or ".."))
            return true;

        var next = Uri.UnescapeDataString(current);
        if (string.Equals(next, current, StringComparison.Ordinal))
            return false;
        current = next;
    }

    // Fail closed if percent-encoding keeps mutating past 6 passes.
    return true;
}

static string ToNpgsqlConnectionString(string databaseUrl)
{
    if (!databaseUrl.StartsWith("postgres://", StringComparison.OrdinalIgnoreCase) &&
        !databaseUrl.StartsWith("postgresql://", StringComparison.OrdinalIgnoreCase))
    {
        return databaseUrl;
    }

    var uri = new Uri(databaseUrl);
    var userInfo = uri.UserInfo.Split(':', 2);
    var builder = new NpgsqlConnectionStringBuilder
    {
        Host = uri.Host,
        Port = uri.Port > 0 ? uri.Port : 5432,
        Database = uri.AbsolutePath.TrimStart('/'),
        Username = userInfo.Length > 0 ? Uri.UnescapeDataString(userInfo[0]) : string.Empty,
        Password = userInfo.Length > 1 ? Uri.UnescapeDataString(userInfo[1]) : string.Empty,
        SslMode = SslMode.Require
    };

    if (!string.IsNullOrEmpty(uri.Query))
    {
        foreach (var pair in uri.Query.TrimStart('?').Split('&', StringSplitOptions.RemoveEmptyEntries))
        {
            var kv = pair.Split('=', 2);
            if (kv.Length == 2 && string.Equals(kv[0], "sslmode", StringComparison.OrdinalIgnoreCase) &&
                Enum.TryParse<SslMode>(Uri.UnescapeDataString(kv[1]), ignoreCase: true, out var sslMode))
            {
                builder.SslMode = sslMode;
            }
        }
    }

    return builder.ConnectionString;
}

public partial class Program { }
