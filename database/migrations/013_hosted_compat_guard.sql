-- Z-Brain 013: hosted Supabase compatibility guard (additive, non-destructive)
--
-- Never creates or redefines auth schema, auth.users, auth.uid(), or Auth roles.
-- Never DROP TRIGGER on auth.users.
-- Attaches public.handle_new_user only when trigger name on_auth_user_created
-- is absent, so an existing Auth profile trigger is left unchanged.

DO $$
BEGIN
    IF to_regclass('auth.users') IS NULL THEN
        RAISE NOTICE '013: auth.users not present; skipping profile sync trigger';
        RETURN;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'auth'
          AND c.relname = 'users'
          AND NOT t.tgisinternal
          AND t.tgname = 'on_auth_user_created'
    ) THEN
        RAISE NOTICE '013: on_auth_user_created already exists on auth.users; not replaced';
        RETURN;
    END IF;

    IF to_regprocedure('public.handle_new_user()') IS NULL THEN
        RAISE NOTICE '013: public.handle_new_user() missing; not creating an Auth trigger';
        RETURN;
    END IF;

    CREATE TRIGGER on_auth_user_created
        AFTER INSERT ON auth.users
        FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

    RAISE NOTICE '013: created on_auth_user_created because none existed';
END
$$;

COMMENT ON TABLE public.embeddings IS
    'Vector index (vector(1536)). Gemini gemini-embedding-001 / gemini-embedding-2 default to 3072; the backend MUST request output_dimensionality=1536 and, for gemini-embedding-001, L2-normalize truncated vectors.';
