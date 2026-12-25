-- Slice 4A: Isolated CityVille schema for besuper/CityVilleDotnet EF Core (Npgsql).
-- Never grants access to anon or authenticated roles; game server connects with service credentials.
-- Guest Play (guest_<random_id>) is strictly in-memory and never stored here.

CREATE SCHEMA IF NOT EXISTS cityville;

REVOKE ALL ON SCHEMA cityville FROM PUBLIC, anon, authenticated;

CREATE TABLE IF NOT EXISTS cityville.players (
    id UUID PRIMARY KEY REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    snuid BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 10000000) UNIQUE NOT NULL,
    username VARCHAR(32) NOT NULL DEFAULT 'Mayor',
    level INTEGER NOT NULL DEFAULT 1,
    xp INTEGER NOT NULL DEFAULT 0,
    gold INTEGER NOT NULL DEFAULT 1000,
    cash INTEGER NOT NULL DEFAULT 5,
    energy INTEGER NOT NULL DEFAULT 25,
    energy_max INTEGER NOT NULL DEFAULT 25,
    active_lease_id UUID,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cityville_players_snuid
    ON cityville.players (snuid);

CREATE TABLE IF NOT EXISTS cityville.worlds (
    id UUID PRIMARY KEY,
    player_id UUID NOT NULL REFERENCES cityville.players(id) ON DELETE CASCADE,
    world_type VARCHAR(32) NOT NULL DEFAULT 'main',
    size_x INTEGER NOT NULL DEFAULT 30,
    size_y INTEGER NOT NULL DEFAULT 30
);

CREATE INDEX IF NOT EXISTS idx_cityville_worlds_player
    ON cityville.worlds (player_id);

CREATE TABLE IF NOT EXISTS cityville.world_objects (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    world_id UUID NOT NULL REFERENCES cityville.worlds(id) ON DELETE CASCADE,
    item_name VARCHAR(64) NOT NULL,
    class_name VARCHAR(64) NOT NULL,
    state VARCHAR(32) NOT NULL DEFAULT 'grown',
    position_x INTEGER NOT NULL DEFAULT 0,
    position_y INTEGER NOT NULL DEFAULT 0,
    -- Replaces SQL Server-only IsSparse() from upstream WorldObjectConfiguration.cs
    bought_business_count INTEGER
);

CREATE INDEX IF NOT EXISTS idx_cityville_world_objects_world
    ON cityville.world_objects (world_id);

CREATE INDEX IF NOT EXISTS idx_cityville_world_objects_class
    ON cityville.world_objects (class_name);

CREATE TABLE IF NOT EXISTS cityville.seen_flags (
    player_id UUID NOT NULL REFERENCES cityville.players(id) ON DELETE CASCADE,
    flag_key VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, flag_key)
);

-- Enable Row Level Security and revoke all browser-facing privileges (defense in depth).
ALTER TABLE cityville.players ENABLE ROW LEVEL SECURITY;
ALTER TABLE cityville.worlds ENABLE ROW LEVEL SECURITY;
ALTER TABLE cityville.world_objects ENABLE ROW LEVEL SECURITY;
ALTER TABLE cityville.seen_flags ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE cityville.players FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE cityville.worlds FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE cityville.world_objects FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE cityville.seen_flags FROM PUBLIC, anon, authenticated;
