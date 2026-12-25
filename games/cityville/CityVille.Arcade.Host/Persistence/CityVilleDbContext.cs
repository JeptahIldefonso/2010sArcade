using Microsoft.EntityFrameworkCore;

namespace CityVille.Arcade.Host.Persistence;

public sealed class CityVillePlayerEntity
{
    public Guid Id { get; set; }
    public long Snuid { get; set; }
    public string Username { get; set; } = "Mayor";
    public int Level { get; set; } = 1;
    public int Xp { get; set; }
    public int Gold { get; set; } = 1000;
    public int Cash { get; set; } = 5;
    public int Energy { get; set; } = 25;
    public int EnergyMax { get; set; } = 25;
    public Guid? ActiveLeaseId { get; set; }
    public DateTimeOffset UpdatedAt { get; set; } = DateTimeOffset.UtcNow;

    public List<CityVilleWorldEntity> Worlds { get; set; } = [];
    public List<CityVilleSeenFlagEntity> SeenFlags { get; set; } = [];
}

public sealed class CityVilleWorldEntity
{
    public Guid Id { get; set; }
    public Guid PlayerId { get; set; }
    public string WorldType { get; set; } = "main";
    public int SizeX { get; set; } = 30;
    public int SizeY { get; set; } = 30;

    public List<CityVilleWorldObjectEntity> Objects { get; set; } = [];
}

public sealed class CityVilleWorldObjectEntity
{
    public long Id { get; set; }
    public Guid WorldId { get; set; }
    public string ItemName { get; set; } = string.Empty;
    public string ClassName { get; set; } = string.Empty;
    public string State { get; set; } = "grown";
    public int PositionX { get; set; }
    public int PositionY { get; set; }
    public int? BoughtBusinessCount { get; set; }
}

public sealed class CityVilleSeenFlagEntity
{
    public Guid PlayerId { get; set; }
    public string FlagKey { get; set; } = string.Empty;
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
}

/// <summary>
/// Isolated PostgreSQL EF Core DbContext mirroring besuper/CityVilleDotnet's core schema
/// under `cityville` default schema, with SQL Server-only IsSparse() removed.
/// </summary>
public sealed class CityVilleDbContext(DbContextOptions<CityVilleDbContext> options) : DbContext(options)
{
    public const string DefaultSchema = "cityville";

    public DbSet<CityVillePlayerEntity> Players => Set<CityVillePlayerEntity>();
    public DbSet<CityVilleWorldEntity> Worlds => Set<CityVilleWorldEntity>();
    public DbSet<CityVilleWorldObjectEntity> WorldObjects => Set<CityVilleWorldObjectEntity>();
    public DbSet<CityVilleSeenFlagEntity> SeenFlags => Set<CityVilleSeenFlagEntity>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        base.OnModelCreating(modelBuilder);
        modelBuilder.HasDefaultSchema(DefaultSchema);

        modelBuilder.Entity<CityVillePlayerEntity>(entity =>
        {
            entity.ToTable("players");
            entity.HasKey(x => x.Id);
            entity.Property(x => x.Id).HasColumnName("id").ValueGeneratedNever();
            entity.Property(x => x.Snuid).HasColumnName("snuid").ValueGeneratedOnAdd();
            entity.Property(x => x.Username).HasColumnName("username").HasMaxLength(32);
            entity.Property(x => x.Level).HasColumnName("level");
            entity.Property(x => x.Xp).HasColumnName("xp");
            entity.Property(x => x.Gold).HasColumnName("gold");
            entity.Property(x => x.Cash).HasColumnName("cash");
            entity.Property(x => x.Energy).HasColumnName("energy");
            entity.Property(x => x.EnergyMax).HasColumnName("energy_max");
            entity.Property(x => x.ActiveLeaseId).HasColumnName("active_lease_id");
            entity.Property(x => x.UpdatedAt).HasColumnName("updated_at");
            entity.HasIndex(x => x.Snuid).IsUnique();
            entity.HasMany(x => x.Worlds).WithOne().HasForeignKey(w => w.PlayerId).OnDelete(DeleteBehavior.Cascade);
            entity.HasMany(x => x.SeenFlags).WithOne().HasForeignKey(f => f.PlayerId).OnDelete(DeleteBehavior.Cascade);
        });

        modelBuilder.Entity<CityVilleWorldEntity>(entity =>
        {
            entity.ToTable("worlds");
            entity.HasKey(x => x.Id);
            entity.Property(x => x.Id).HasColumnName("id").ValueGeneratedNever();
            entity.Property(x => x.PlayerId).HasColumnName("player_id");
            entity.Property(x => x.WorldType).HasColumnName("world_type").HasMaxLength(32);
            entity.Property(x => x.SizeX).HasColumnName("size_x");
            entity.Property(x => x.SizeY).HasColumnName("size_y");
            entity.HasIndex(x => x.PlayerId);
            entity.HasMany(x => x.Objects).WithOne().HasForeignKey(o => o.WorldId).OnDelete(DeleteBehavior.Cascade);
        });

        modelBuilder.Entity<CityVilleWorldObjectEntity>(entity =>
        {
            entity.ToTable("world_objects");
            entity.HasKey(x => x.Id);
            entity.Property(x => x.Id).HasColumnName("id").ValueGeneratedOnAdd();
            entity.Property(x => x.WorldId).HasColumnName("world_id");
            entity.Property(x => x.ItemName).HasColumnName("item_name").HasMaxLength(64);
            entity.Property(x => x.ClassName).HasColumnName("class_name").HasMaxLength(64);
            entity.Property(x => x.State).HasColumnName("state").HasMaxLength(32);
            entity.Property(x => x.PositionX).HasColumnName("position_x");
            entity.Property(x => x.PositionY).HasColumnName("position_y");
            entity.Property(x => x.BoughtBusinessCount).HasColumnName("bought_business_count");
            entity.HasIndex(x => x.WorldId);
            entity.HasIndex(x => x.ClassName);
        });

        modelBuilder.Entity<CityVilleSeenFlagEntity>(entity =>
        {
            entity.ToTable("seen_flags");
            entity.HasKey(x => new { x.PlayerId, x.FlagKey });
            entity.Property(x => x.PlayerId).HasColumnName("player_id");
            entity.Property(x => x.FlagKey).HasColumnName("flag_key").HasMaxLength(64);
            entity.Property(x => x.CreatedAt).HasColumnName("created_at");
        });
    }
}
