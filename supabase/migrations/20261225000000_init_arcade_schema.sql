-- Slice 1A: Core 2010s Arcade schema and strict RLS policies.
-- Guest Play (guest_<random_id>) is strictly in-memory and never stored here.

CREATE TABLE IF NOT EXISTS public.user_profiles (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    legacy_uid BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 10000000) UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS public.game_saves (
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    game_slug TEXT NOT NULL CHECK (char_length(game_slug) > 0),
    save_data JSONB NOT NULL,
    active_lease_id UUID,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, game_slug)
);

CREATE TABLE IF NOT EXISTS public.game_save_backups (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    game_slug TEXT NOT NULL CHECK (char_length(game_slug) > 0),
    save_data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_game_save_backups_lookup
    ON public.game_save_backups (user_id, game_slug, created_at DESC);

-- Enable Row Level Security on all public tables.
ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.game_saves ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.game_save_backups ENABLE ROW LEVEL SECURITY;

-- Defense in depth: deny all direct browser writes and anon access.
REVOKE ALL ON TABLE public.user_profiles FROM anon, authenticated;
REVOKE ALL ON TABLE public.game_saves FROM anon, authenticated;
REVOKE ALL ON TABLE public.game_save_backups FROM anon, authenticated;

GRANT SELECT ON TABLE public.user_profiles TO authenticated;
GRANT SELECT ON TABLE public.game_saves TO authenticated;
GRANT SELECT ON TABLE public.game_save_backups TO authenticated;

-- Authenticated users may SELECT only their own rows.
CREATE POLICY "user_profiles_select_own"
    ON public.user_profiles
    FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);

CREATE POLICY "game_saves_select_own"
    ON public.game_saves
    FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);

CREATE POLICY "game_save_backups_select_own"
    ON public.game_save_backups
    FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);
