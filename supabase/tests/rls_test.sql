-- Frozen RLS verification tests for Slice 1A (2010s Arcade)
-- Run via: supabase test db (or psql inside transaction)

BEGIN;

-- Create two test auth users
INSERT INTO auth.users (id, email)
VALUES
  ('11111111-1111-1111-1111-111111111111', 'player1@example.com'),
  ('22222222-2222-2222-2222-222222222222', 'player2@example.com')
ON CONFLICT (id) DO NOTHING;

-- Seed as service_role (bypassing RLS)
INSERT INTO public.user_profiles (user_id)
VALUES
  ('11111111-1111-1111-1111-111111111111'),
  ('22222222-2222-2222-2222-222222222222');

INSERT INTO public.game_saves (user_id, game_slug, save_data)
VALUES
  ('11111111-1111-1111-1111-111111111111', 'social_empires', '{"food": 700}'::jsonb),
  ('22222222-2222-2222-2222-222222222222', 'social_empires', '{"food": 999}'::jsonb);

INSERT INTO public.game_save_backups (user_id, game_slug, save_data)
VALUES
  ('11111111-1111-1111-1111-111111111111', 'social_empires', '{"food": 650}'::jsonb),
  ('22222222-2222-2222-2222-222222222222', 'social_empires', '{"food": 900}'::jsonb);

-- 1. Verify legacy_uid starts at >= 10,000,000
DO $$
DECLARE
  min_uid BIGINT;
BEGIN
  SELECT MIN(legacy_uid) INTO min_uid FROM public.user_profiles;
  IF min_uid < 10000000 THEN
    RAISE EXCEPTION 'Expected legacy_uid >= 10000000, got %', min_uid;
  END IF;
END $$;

-- 2. Act as authenticated player 1: can SELECT only own rows
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111", "role": "authenticated"}';

DO $$
DECLARE
  profile_count INT;
  save_count INT;
  backup_count INT;
  other_count INT;
BEGIN
  SELECT COUNT(*) INTO profile_count FROM public.user_profiles;
  SELECT COUNT(*) INTO save_count FROM public.game_saves;
  SELECT COUNT(*) INTO backup_count FROM public.game_save_backups;
  SELECT COUNT(*) INTO other_count FROM public.game_saves WHERE user_id = '22222222-2222-2222-2222-222222222222';

  IF profile_count <> 1 OR save_count <> 1 OR backup_count <> 1 OR other_count <> 0 THEN
    RAISE EXCEPTION 'RLS SELECT isolation failed: profiles=%, saves=%, backups=%, other=%',
      profile_count, save_count, backup_count, other_count;
  END IF;
END $$;

-- 3. Authenticated player 1 MUST be denied direct INSERT/UPDATE/DELETE
DO $$
BEGIN
  BEGIN
    INSERT INTO public.game_saves (user_id, game_slug, save_data)
    VALUES ('11111111-1111-1111-1111-111111111111', 'hack', '{}'::jsonb);
    RAISE EXCEPTION 'Expected INSERT denial for authenticated role';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    UPDATE public.game_saves SET save_data = '{"food": 999999}'::jsonb
    WHERE user_id = '11111111-1111-1111-1111-111111111111';
    RAISE EXCEPTION 'Expected UPDATE denial for authenticated role';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    DELETE FROM public.game_saves
    WHERE user_id = '11111111-1111-1111-1111-111111111111';
    RAISE EXCEPTION 'Expected DELETE denial for authenticated role';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;

-- 4. Anon role MUST see 0 rows and be denied writes
SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{}';

DO $$
DECLARE
  c INT;
BEGIN
  SELECT COUNT(*) INTO c FROM public.game_saves;
  IF c <> 0 THEN
    RAISE EXCEPTION 'Expected anon SELECT count 0, got %', c;
  END IF;

  BEGIN
    INSERT INTO public.user_profiles (user_id)
    VALUES ('33333333-3333-3333-3333-333333333333');
    RAISE EXCEPTION 'Expected INSERT denial for anon role';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;

ROLLBACK;
