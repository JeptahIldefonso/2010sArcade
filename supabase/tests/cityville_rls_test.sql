-- Frozen RLS verification tests for Slice 4A (isolated cityville schema)
-- Run via: supabase test db (or psql inside transaction)

BEGIN;

INSERT INTO auth.users (id, email)
VALUES
  ('11111111-1111-1111-1111-111111111111', 'cv-player1@example.com'),
  ('22222222-2222-2222-2222-222222222222', 'cv-player2@example.com')
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.user_profiles (user_id)
VALUES
  ('11111111-1111-1111-1111-111111111111'),
  ('22222222-2222-2222-2222-222222222222')
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO cityville.players (id, username)
VALUES
  ('11111111-1111-1111-1111-111111111111', 'MayorOne'),
  ('22222222-2222-2222-2222-222222222222', 'MayorTwo');

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111", "role": "authenticated"}';

DO $$
BEGIN
  BEGIN
    PERFORM COUNT(*) FROM cityville.players;
    RAISE EXCEPTION 'Expected authenticated access denial on cityville schema';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;

SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{}';

DO $$
BEGIN
  BEGIN
    PERFORM COUNT(*) FROM cityville.players;
    RAISE EXCEPTION 'Expected anon access denial on cityville schema';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;

ROLLBACK;
