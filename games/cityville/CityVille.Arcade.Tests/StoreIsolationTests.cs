using CityVille.Arcade.Host.Persistence;
using Microsoft.EntityFrameworkCore;
using Xunit;

namespace CityVille.Arcade.Tests;

public sealed class StoreIsolationTests
{
    private static readonly Guid UserA = Guid.Parse("11111111-1111-1111-1111-111111111111");
    private static readonly Guid Lease1 = Guid.Parse("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa");
    private static readonly Guid Lease2 = Guid.Parse("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb");

    [Fact]
    public async Task GuestStore_IsolatesStateAndEvictsExpiredEntries()
    {
        var store = new GuestInMemoryStore(ttl: TimeSpan.FromMinutes(30), maxSessions: 10);
        var now = DateTimeOffset.UtcNow;

        var initial = await store.GetOrCreateAsync("guest_0123456789abcdef01234567", now);
        Assert.Equal("guest_0123456789abcdef01234567", initial.GuestId);
        Assert.Equal(1000, initial.Gold);

        initial.SeenFlags.Add("tutorial_done");
        await store.SaveAsync("guest_0123456789abcdef01234567", initial, now);

        var reloaded = await store.GetOrCreateAsync("guest_0123456789abcdef01234567", now.AddMinutes(5));
        Assert.Contains("tutorial_done", reloaded.SeenFlags);

        var expired = await store.GetOrCreateAsync("guest_0123456789abcdef01234567", now.AddMinutes(31));
        Assert.DoesNotContain("tutorial_done", expired.SeenFlags);
    }

    [Fact]
    public async Task UserStore_RejectsGuestIdsAndEnforcesLeaseFencing()
    {
        var store = new InMemoryUserCityVilleStore();

        await Assert.ThrowsAsync<ArgumentException>(() =>
            store.ClaimLeaseAsync("guest_0123456789abcdef01234567", Lease1));

        var state = await store.GetOrCreateAsync(UserA, Lease1);
        Assert.Equal(Lease1, state.ActiveLeaseId);

        state.SeenFlags.Add("tab1");
        await store.SaveAsync(UserA, Lease1, state);

        // Tab 2 claims the lease, fencing Tab 1
        await store.ClaimLeaseAsync(UserA, Lease2);

        state.SeenFlags.Add("stale_tab1");
        await Assert.ThrowsAsync<LeaseConflictException>(() =>
            store.SaveAsync(UserA, Lease1, state));

        var persisted = await store.GetAsync(UserA);
        Assert.NotNull(persisted);
        Assert.Equal(Lease2, persisted.ActiveLeaseId);
        Assert.Contains("tab1", persisted.SeenFlags);
        Assert.DoesNotContain("stale_tab1", persisted.SeenFlags);
    }

    [Fact]
    public void DbContext_UsesIsolatedCityVilleSchemaWithoutSqlServerSparse()
    {
        var options = new DbContextOptionsBuilder<CityVilleDbContext>()
            .UseNpgsql("Host=localhost;Database=postgres;Username=postgres;Password=postgres")
            .Options;

        using var db = new CityVilleDbContext(options);
        var model = db.Model;

        Assert.Equal("cityville", model.GetDefaultSchema());
        var playerEntity = model.FindEntityType(typeof(CityVillePlayerEntity));
        Assert.NotNull(playerEntity);
        Assert.Equal("cityville", playerEntity.GetSchema());
        Assert.Equal("players", playerEntity.GetTableName());

        var worldObject = model.FindEntityType(typeof(CityVilleWorldObjectEntity));
        Assert.NotNull(worldObject);
        var allAnnotations = worldObject.GetProperties()
            .SelectMany(p => p.GetAnnotations())
            .Select(a => a.Name)
            .ToList();
        Assert.DoesNotContain(allAnnotations, name => name.Contains("Sparse", StringComparison.OrdinalIgnoreCase));
    }
}
