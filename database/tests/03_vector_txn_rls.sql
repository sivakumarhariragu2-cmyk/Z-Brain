-- pgvector similarity, transaction rollback, invalid inputs, RLS isolation.

SELECT zbrain_test.assert(
    (
        SELECT count(*) >= 2 FROM public.embeddings
        WHERE org_id = '10000000-0000-4000-a000-000000000001'
    ),
    'embeddings_seeded',
    'Northstar SAMPLE claims must have vectors'
);

SELECT zbrain_test.assert(
    (
        SELECT e2.owner_id
        FROM public.embeddings e1
        JOIN public.embeddings e2
          ON e2.org_id = e1.org_id
         AND e2.id <> e1.id
        WHERE e1.owner_id = '31000000-0000-4000-a000-000000000002'
        ORDER BY e1.embedding <=> e2.embedding
        LIMIT 1
    ) IS NOT NULL,
    'pgvector_cosine_query',
    'Cosine distance operator <=> must return a nearest neighbor'
);

-- Nearest neighbor of a claim embedding should be another Northstar vector, not Cedar.
SELECT zbrain_test.assert(
    (
        SELECT e2.org_id
        FROM public.embeddings e1
        JOIN public.embeddings e2 ON e2.id <> e1.id
        WHERE e1.owner_id = '31000000-0000-4000-a000-000000000001'
        ORDER BY e1.embedding <=> e2.embedding
        LIMIT 1
    ) = '10000000-0000-4000-a000-000000000001',
    'pgvector_neighbor_same_org_in_seed',
    'With distinct sample vectors, nearest neighbor of a Northstar claim stays in Northstar'
);

-- Transaction rollback
DO $$
DECLARE
    v_before integer;
    v_after integer;
BEGIN
    SELECT count(*) INTO v_before FROM public.claims WHERE org_id = '10000000-0000-4000-a000-000000000001';
    BEGIN
        INSERT INTO public.claims (org_id, claim_key, lifecycle_status, is_sample_data)
        VALUES ('10000000-0000-4000-a000-000000000001', 'ROL-001', 'draft', true);
        RAISE EXCEPTION 'intentional rollback';
    EXCEPTION WHEN others THEN
        IF SQLERRM <> 'intentional rollback' THEN
            RAISE;
        END IF;
    END;
    SELECT count(*) INTO v_after FROM public.claims WHERE org_id = '10000000-0000-4000-a000-000000000001';
    PERFORM zbrain_test.assert(v_before = v_after, 'transaction_rollback',
        'Rolled-back insert must not persist');
END
$$;

-- Invalid inputs
DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    BEGIN
        INSERT INTO public.claims (org_id, claim_key, is_sample_data)
        VALUES ('10000000-0000-4000-a000-000000000001', 'bad key', true);
    EXCEPTION WHEN check_violation THEN
        v_failed := true;
    END;
    PERFORM zbrain_test.assert(v_failed, 'invalid_claim_key_rejected',
        'claim_key must match PREFIX-000 pattern');
END
$$;

DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    BEGIN
        INSERT INTO public.claim_versions (
            org_id, claim_id, version_number, statement, valid_from, valid_until
        ) VALUES (
            '10000000-0000-4000-a000-000000000001',
            '30000000-0000-4000-a000-000000000002',
            99,
            'bad window',
            timestamptz '2026-01-01 00:00+00',
            timestamptz '2025-01-01 00:00+00'
        );
    EXCEPTION WHEN check_violation THEN
        v_failed := true;
    END;
    PERFORM zbrain_test.assert(v_failed, 'invalid_valid_until_rejected',
        'valid_until must be greater than valid_from');
END
$$;

DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    BEGIN
        INSERT INTO public.claim_versions (
            org_id, claim_id, version_number, statement, confidence
        ) VALUES (
            '10000000-0000-4000-a000-000000000001',
            '30000000-0000-4000-a000-000000000002',
            98,
            'bad confidence',
            1.500
        );
    EXCEPTION WHEN check_violation THEN
        v_failed := true;
    END;
    PERFORM zbrain_test.assert(v_failed, 'invalid_confidence_rejected',
        'confidence must be between 0 and 1');
END
$$;

-- RLS tester role
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'zbrain_rls_user') THEN
        CREATE ROLE zbrain_rls_user LOGIN PASSWORD 'rls_local_only'
            NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOBYPASSRLS;
    END IF;
    GRANT authenticated TO zbrain_rls_user;
    GRANT USAGE ON SCHEMA public TO zbrain_rls_user;
    GRANT USAGE ON SCHEMA auth TO zbrain_rls_user;
    GRANT SELECT ON auth.users TO zbrain_rls_user;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO zbrain_rls_user;
    GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO zbrain_rls_user;
END
$$;

-- Alice (Northstar owner) must not see Cedar claims.
DO $$
DECLARE
    v_cedar integer;
    v_north integer;
BEGIN
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-a000-000000000001', false);
    SET SESSION AUTHORIZATION zbrain_rls_user;
    SET ROLE authenticated;
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-a000-000000000001', false);

    SELECT count(*) INTO v_cedar FROM public.claims
     WHERE org_id = '10000000-0000-4000-a000-000000000002';
    SELECT count(*) INTO v_north FROM public.claims
     WHERE org_id = '10000000-0000-4000-a000-000000000001';

    RESET SESSION AUTHORIZATION;
    PERFORM set_config('app.current_user_id', '', false);

    PERFORM zbrain_test.assert(v_cedar = 0, 'rls_hides_other_org_claims',
        format('Alice saw %s Cedar claims; expected 0', v_cedar));
    PERFORM zbrain_test.assert(v_north > 0, 'rls_allows_own_org_claims',
        format('Alice saw %s Northstar claims; expected > 0', v_north));
END
$$;

-- Cara (Cedar) must not see Northstar documents.
DO $$
DECLARE
    v_ns integer;
    v_cedar integer;
BEGIN
    SET SESSION AUTHORIZATION zbrain_rls_user;
    SET ROLE authenticated;
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-a000-000000000003', false);

    SELECT count(*) INTO v_ns FROM public.documents
     WHERE org_id = '10000000-0000-4000-a000-000000000001';
    SELECT count(*) INTO v_cedar FROM public.documents
     WHERE org_id = '10000000-0000-4000-a000-000000000002';

    RESET SESSION AUTHORIZATION;
    PERFORM set_config('app.current_user_id', '', false);

    PERFORM zbrain_test.assert(v_ns = 0, 'rls_hides_other_org_documents',
        format('Cara saw %s Northstar documents; expected 0', v_ns));
    PERFORM zbrain_test.assert(v_cedar > 0, 'rls_allows_own_org_documents',
        format('Cara saw %s Cedar documents; expected > 0', v_cedar));
END
$$;

-- Viewer-equivalent: Bob is editor so insert is allowed; test viewer denial via temporary role change.
DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    UPDATE public.organization_members
       SET role = 'viewer'
     WHERE user_id = '00000000-0000-4000-a000-000000000002';

    SET SESSION AUTHORIZATION zbrain_rls_user;
    SET ROLE authenticated;
    PERFORM set_config('app.current_user_id', '00000000-0000-4000-a000-000000000002', false);

    BEGIN
        INSERT INTO public.claims (org_id, claim_key, is_sample_data)
        VALUES ('10000000-0000-4000-a000-000000000001', 'VW-001', true);
    EXCEPTION WHEN insufficient_privilege OR check_violation THEN
        v_failed := true;
    WHEN others THEN
        -- RLS WITH CHECK failures surface as insufficient_privilege or 'new row violates row-level security policy'
        IF SQLERRM ILIKE '%row-level security%' THEN
            v_failed := true;
        ELSE
            RESET SESSION AUTHORIZATION;
            RAISE;
        END IF;
    END;

    RESET SESSION AUTHORIZATION;
    PERFORM set_config('app.current_user_id', '', false);

    UPDATE public.organization_members
       SET role = 'editor'
     WHERE user_id = '00000000-0000-4000-a000-000000000002';

    PERFORM zbrain_test.assert(v_failed, 'rls_viewer_cannot_insert_claims',
        'Viewers must fail INSERT on claims');
END
$$;

SELECT zbrain_test.assert(
    (SELECT has_disputes FROM public.knowledge_answers
      WHERE id = '81000000-0000-4000-a000-000000000001'),
    'dispute_aware_answer_flagged',
    'Citations that include an open contradiction must set has_disputes'
);
