using System.Collections.Concurrent;
using Microsoft.EntityFrameworkCore;

namespace CityVille.Arcade.Host.Persistence;

public sealed class LeaseConflictException(string message) : Exception(message);

public sealed class CityVillePlayerState
{
    public Guid? UserId { get; init; }
    public string? GuestId { get; init; }
    public Guid? ActiveLeaseId { get; set; }
    public string Username { get; set; } = "Mayor";
    public int Level { get; set; } = 1;
    public int Xp { get; set; }
    public int Gold { get; set; } = 1000;
    public int Cash { get; set; } = 5;
    public int Energy { get; set; } = 25;
    public int EnergyMax { get; set; } = 25;
    public HashSet<string> SeenFlags { get; set; } = new(StringComparer.Ordinal);
    public DateTimeOffset UpdatedAt { get; set; } = DateTimeOffset.UtcNow;

    public CityVillePlayerState Clone() => new()
    {
        UserId = UserId,
        GuestId = GuestId,
        ActiveLeaseId = ActiveLeaseId,
        Username = Username,
        Level = Level,
        Xp = Xp,
        Gold = Gold,
        Cash = Cash,
        Energy = Energy,
        EnergyMax = EnergyMax,
        SeenFlags = new HashSet<string>(SeenFlags, StringComparer.Ordinal),
        UpdatedAt = UpdatedAt
    };
}

public interface IUserCityVilleStore
{
    Task<CityVillePlayerState> GetOrCreateAsync(Guid userId, Guid leaseId, CancellationToken ct = default);
    Task<CityVillePlayerState?> GetAsync(Guid userId, CancellationToken ct = default);
    Task ClaimLeaseAsync(Guid userId, Guid leaseId, CancellationToken ct = default);
    Task SaveAsync(Guid userId, Guid leaseId, CityVillePlayerState state, CancellationToken ct = default);
    object DebugSnapshot();
}

/// <summary>
/// Strictly in-memory guest session store with TTL eviction and bounded capacity.
/// Never touches PostgreSQL or container disk.
/// </summary>
public sealed class GuestInMemoryStore(TimeSpan? ttl = null, int maxSessions = 512)
{
    private readonly TimeSpan _ttl = ttl ?? TimeSpan.FromMinutes(30);
    private readonly int _maxSessions = Math.Max(1, maxSessions);
    private readonly ConcurrentDictionary<string, Entry> _sessions = new(StringComparer.Ordinal);
    private readonly object _evictLock = new();

    public Task<CityVillePlayerState> GetOrCreateAsync(string guestId, DateTimeOffset? now = null)
    {
        ValidateGuestId(guestId);
        var ts = now ?? DateTimeOffset.UtcNow;
        EvictExpired(ts);

        if (_sessions.TryGetValue(guestId, out var existing) && (ts - existing.CreatedAt) <= _ttl)
        {
            existing.LastSeen = ts;
            return Task.FromResult(existing.State.Clone());
        }

        var starter = new CityVillePlayerState
        {
            GuestId = guestId,
            Username = "Guest Mayor",
            UpdatedAt = ts
        };
        _sessions[guestId] = new Entry(starter.Clone(), ts, ts);
        EnforceCap();
        return Task.FromResult(starter);
    }

    public const int MaxSeenFlags = 256;

    public Task SaveAsync(string guestId, CityVillePlayerState state, DateTimeOffset? now = null)
    {
        ValidateGuestId(guestId);
        var ts = now ?? DateTimeOffset.UtcNow;
        EvictExpired(ts);
        var copy = state.Clone();
        if (copy.SeenFlags.Count > MaxSeenFlags)
        {
            copy.SeenFlags = copy.SeenFlags.Take(MaxSeenFlags).ToHashSet(StringComparer.Ordinal);
        }
        copy.UpdatedAt = ts;
        var createdAt = _sessions.TryGetValue(guestId, out var existing) ? existing.CreatedAt : ts;
        _sessions[guestId] = new Entry(copy, createdAt, ts);
        EnforceCap();
        return Task.CompletedTask;
    }

    private void EvictExpired(DateTimeOffset now)
    {
        foreach (var kvp in _sessions)
        {
            if ((now - kvp.Value.CreatedAt) > _ttl)
            {
                _sessions.TryRemove(kvp.Key, out _);
            }
        }
    }

    private void EnforceCap()
    {
        if (_sessions.Count <= _maxSessions)
            return;

        lock (_evictLock)
        {
            var excess = _sessions.Count - _maxSessions;
            if (excess <= 0)
                return;

            var keysToRemove = _sessions
                .OrderBy(kvp => kvp.Value.LastSeen)
                .Take(excess)
                .Select(kvp => kvp.Key)
                .ToList();

            foreach (var key in keysToRemove)
            {
                _sessions.TryRemove(key, out _);
            }
        }
    }

    private static void ValidateGuestId(string guestId)
    {
        if (string.IsNullOrWhiteSpace(guestId) || !guestId.StartsWith("guest_", StringComparison.Ordinal))
            throw new ArgumentException("GuestInMemoryStore only accepts guest_* identifiers.", nameof(guestId));
    }

    private sealed class Entry(CityVillePlayerState state, DateTimeOffset createdAt, DateTimeOffset lastSeen)
    {
        public CityVillePlayerState State { get; set; } = state;
        public DateTimeOffset CreatedAt { get; } = createdAt;
        public DateTimeOffset LastSeen { get; set; } = lastSeen;
    }
}

/// <summary>
/// Thread-safe in-memory user store for unit tests and clean-checkout E2E runs without Postgres.
/// Mirrors PostgresCityVilleStore guest rejection and active_lease_id fencing semantics.
/// </summary>
public sealed class InMemoryUserCityVilleStore : IUserCityVilleStore
{
    private readonly ConcurrentDictionary<Guid, CityVillePlayerState> _users = new();
    private readonly object _lock = new();

    public Task ClaimLeaseAsync(string userId, Guid leaseId, CancellationToken ct = default)
    {
        if (userId.StartsWith("guest_", StringComparison.Ordinal))
            throw new ArgumentException("Guest IDs are strictly ephemeral and cannot access persistent user storage.", nameof(userId));
        if (!Guid.TryParse(userId, out var parsed))
            throw new ArgumentException("User ID must be a valid UUID.", nameof(userId));
        return ClaimLeaseAsync(parsed, leaseId, ct);
    }

    public Task ClaimLeaseAsync(Guid userId, Guid leaseId, CancellationToken ct = default)
    {
        lock (_lock)
        {
            if (_users.TryGetValue(userId, out var existing))
            {
                existing.ActiveLeaseId = leaseId;
                existing.UpdatedAt = DateTimeOffset.UtcNow;
            }
            else
            {
                _users[userId] = new CityVillePlayerState
                {
                    UserId = userId,
                    ActiveLeaseId = leaseId,
                    UpdatedAt = DateTimeOffset.UtcNow
                };
            }
        }
        return Task.CompletedTask;
    }

    public Task<CityVillePlayerState> GetOrCreateAsync(Guid userId, Guid leaseId, CancellationToken ct = default)
    {
        lock (_lock)
        {
            if (!_users.TryGetValue(userId, out var existing))
            {
                existing = new CityVillePlayerState
                {
                    UserId = userId,
                    ActiveLeaseId = leaseId,
                    UpdatedAt = DateTimeOffset.UtcNow
                };
                _users[userId] = existing;
            }
            return Task.FromResult(existing.Clone());
        }
    }

    public Task<CityVillePlayerState?> GetAsync(Guid userId, CancellationToken ct = default)
    {
        lock (_lock)
        {
            return Task.FromResult(_users.TryGetValue(userId, out var existing) ? existing.Clone() : null);
        }
    }

    public Task SaveAsync(Guid userId, Guid leaseId, CityVillePlayerState state, CancellationToken ct = default)
    {
        lock (_lock)
        {
            if (_users.TryGetValue(userId, out var existing) &&
                existing.ActiveLeaseId is not null &&
                existing.ActiveLeaseId != leaseId)
            {
                throw new LeaseConflictException($"Stale lease for user {userId} on cityville.");
            }

            var copy = state.Clone();
            copy.ActiveLeaseId = leaseId;
            copy.UpdatedAt = DateTimeOffset.UtcNow;
            _users[userId] = copy;
        }
        return Task.CompletedTask;
    }

    public object DebugSnapshot()
    {
        lock (_lock)
        {
            var ids = _users.Keys.Select(k => k.ToString("D")).ToList();
            var users = _users.ToDictionary(
                kvp => kvp.Key.ToString("D"),
                kvp => new
                {
                    activeLeaseId = kvp.Value.ActiveLeaseId?.ToString("D"),
                    gold = kvp.Value.Gold,
                    seenFlags = kvp.Value.SeenFlags.OrderBy(f => f).ToList()
                });
            return new { userIds = ids, users };
        }
    }
}

/// <summary>
/// PostgreSQL EF Core store backed by the isolated `cityville` schema.
/// Enforces active_lease_id fencing atomically; guest_* IDs are disallowed by Guid typing.
/// Ensures `public.user_profiles(user_id)` exists before inserting `cityville.players` to avoid FK 23503.
/// </summary>
public sealed class PostgresCityVilleStore(IDbContextFactory<CityVilleDbContext> dbFactory) : IUserCityVilleStore
{
    public const int MaxSeenFlags = 256;

    public async Task ClaimLeaseAsync(Guid userId, Guid leaseId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        await EnsureProfileAndPlayerAsync(db, userId, leaseId, ct);
        await db.Database.ExecuteSqlInterpolatedAsync(
            $"UPDATE cityville.players SET active_lease_id = {leaseId}, updated_at = now() WHERE id = {userId}",
            ct);
    }

    public async Task<CityVillePlayerState> GetOrCreateAsync(Guid userId, Guid leaseId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        await EnsureProfileAndPlayerAsync(db, userId, leaseId, ct);

        var entity = await db.Players
            .Include(p => p.SeenFlags)
            .AsNoTracking()
            .FirstAsync(p => p.Id == userId, ct);

        return ToState(entity);
    }

    public async Task<CityVillePlayerState?> GetAsync(Guid userId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Players
            .Include(p => p.SeenFlags)
            .AsNoTracking()
            .FirstOrDefaultAsync(p => p.Id == userId, ct);
        return entity is null ? null : ToState(entity);
    }

    public async Task SaveAsync(Guid userId, Guid leaseId, CityVillePlayerState state, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        await using var tx = await db.Database.BeginTransactionAsync(ct);

        await EnsureProfileAndPlayerAsync(db, userId, leaseId, ct);

        var updated = await db.Players
            .Where(p => p.Id == userId && (p.ActiveLeaseId == null || p.ActiveLeaseId == leaseId))
            .ExecuteUpdateAsync(s => s
                .SetProperty(p => p.ActiveLeaseId, leaseId)
                .SetProperty(p => p.UpdatedAt, DateTimeOffset.UtcNow), ct);

        if (updated == 0)
            throw new LeaseConflictException($"Stale lease for user {userId} on cityville.");

        var currentCount = await db.SeenFlags.CountAsync(f => f.PlayerId == userId, ct);
        var remaining = Math.Max(0, MaxSeenFlags - currentCount);
        foreach (var flag in state.SeenFlags.Take(MaxSeenFlags))
        {
            if (remaining <= 0)
                break;
            if (flag.Length is > 0 and <= 64)
            {
                var inserted = await db.Database.ExecuteSqlInterpolatedAsync(
                    $"INSERT INTO cityville.seen_flags (player_id, flag_key, created_at) VALUES ({userId}, {flag}, now()) ON CONFLICT (player_id, flag_key) DO NOTHING",
                    ct);
                if (inserted > 0)
                    remaining--;
            }
        }

        await tx.CommitAsync(ct);
    }

    private static async Task EnsureProfileAndPlayerAsync(CityVilleDbContext db, Guid userId, Guid leaseId, CancellationToken ct)
    {
        await db.Database.ExecuteSqlInterpolatedAsync(
            $"INSERT INTO public.user_profiles (user_id) VALUES ({userId}) ON CONFLICT (user_id) DO NOTHING",
            ct);
        await db.Database.ExecuteSqlInterpolatedAsync(
            $"INSERT INTO cityville.players (id, active_lease_id, updated_at) VALUES ({userId}, {leaseId}, now()) ON CONFLICT (id) DO NOTHING",
            ct);
    }

    public object DebugSnapshot() => new { mode = "postgres" };

    private static CityVillePlayerState ToState(CityVillePlayerEntity entity) => new()
    {
        UserId = entity.Id,
        ActiveLeaseId = entity.ActiveLeaseId,
        Username = entity.Username,
        Level = entity.Level,
        Xp = entity.Xp,
        Gold = entity.Gold,
        Cash = entity.Cash,
        Energy = entity.Energy,
        EnergyMax = entity.EnergyMax,
        SeenFlags = new HashSet<string>(entity.SeenFlags.Select(f => f.FlagKey), StringComparer.Ordinal),
        UpdatedAt = entity.UpdatedAt
    };
}
