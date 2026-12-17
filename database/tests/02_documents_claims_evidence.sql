-- Duplicate documents, claim history, evidence integrity, lifecycle, temporal queries.

-- Duplicate document hash in the same org must fail.
DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    BEGIN
        INSERT INTO public.documents (
            org_id, title, source_type, content_sha256, status, is_sample_data
        ) VALUES (
            '10000000-0000-4000-a000-000000000001',
            'Duplicate of 2024 policy',
            'policy',
            public.sha256_hex('SAMPLE leave policy 2024 v1'),
            'pending',
            true
        );
    EXCEPTION WHEN unique_violation THEN
        v_failed := true;
    END;
    PERFORM zbrain_test.assert(v_failed, 'duplicate_document_rejected',
        'Same org + SHA-256 must violate unique (org_id, content_sha256)');
END
$$;

-- Same hash in a different org is allowed (tenant-scoped dedup).
DO $$
DECLARE
    v_id uuid;
BEGIN
    INSERT INTO public.documents (
        org_id, title, source_type, content_sha256, status, is_sample_data
    ) VALUES (
        '10000000-0000-4000-a000-000000000002',
        'Cedar copy of a Northstar hash (SAMPLE isolation check)',
        'policy',
        public.sha256_hex('SAMPLE leave policy 2024 v1'),
        'pending',
        true
    ) RETURNING id INTO v_id;
    PERFORM zbrain_test.assert(v_id IS NOT NULL, 'duplicate_hash_allowed_across_orgs',
        'Dedup is per organization, not global');
    DELETE FROM public.documents WHERE id = v_id;
END
$$;

SELECT zbrain_test.assert(
    (SELECT count(*) FROM public.claim_versions
      WHERE claim_id = '30000000-0000-4000-a000-000000000001') >= 1,
    'claim_version_history_exists',
    'PTO-001 must have at least one version'
);

SELECT zbrain_test.assert(
    public.claim_version_as_of(
        '30000000-0000-4000-a000-000000000001',
        timestamptz '2024-06-01 00:00+00'
    ) = '31000000-0000-4000-a000-000000000001',
    'time_machine_2024_pto',
    'As of mid-2024, PTO-001 version 1 must be in force'
);

SELECT zbrain_test.assert(
    public.claim_version_as_of(
        '30000000-0000-4000-a000-000000000001',
        timestamptz '2025-06-01 00:00+00'
    ) IS NULL,
    'time_machine_after_expiry',
    'PTO-001 version expired on 2025-01-10'
);

SELECT zbrain_test.assert(
    (SELECT bool_and(integrity_ok) FROM public.evidence_spans
      WHERE org_id = '10000000-0000-4000-a000-000000000001'),
    'evidence_integrity_ok_on_seed',
    'Seeded excerpts must match document_version extracted_text slices'
);

-- Tampered excerpt is flagged.
DO $$
DECLARE
    v_ok boolean;
    v_doc uuid := '21000000-0000-4000-a000-000000000003';
BEGIN
    INSERT INTO public.evidence_spans (
        org_id, claim_version_id, document_version_id, char_start, char_end, excerpt, excerpt_sha256
    ) VALUES (
        '10000000-0000-4000-a000-000000000001',
        '31000000-0000-4000-a000-000000000003',
        v_doc,
        0, 5,
        'XXXXX',
        public.sha256_hex('XXXXX')
    ) RETURNING integrity_ok INTO v_ok;
    PERFORM zbrain_test.assert(v_ok = false, 'evidence_tamper_detected',
        'Excerpt that does not match the document slice must set integrity_ok=false');
    DELETE FROM public.evidence_spans WHERE excerpt = 'XXXXX';
END
$$;

SELECT zbrain_test.assert(
    EXISTS (
        SELECT 1 FROM public.contradictions
        WHERE id = '50000000-0000-4000-a000-000000000001'
          AND status = 'open'
    ),
    'contradiction_seeded',
    'PTO 18 vs 24 contradiction must exist'
);

-- Duplicate pair in reverse order is rejected.
DO $$
DECLARE
    v_failed boolean := false;
BEGIN
    BEGIN
        INSERT INTO public.contradictions (
            org_id, claim_version_a_id, claim_version_b_id, description
        ) VALUES (
            '10000000-0000-4000-a000-000000000001',
            '31000000-0000-4000-a000-000000000002',
            '31000000-0000-4000-a000-000000000001',
            'reverse pair should collide'
        );
    EXCEPTION WHEN unique_violation THEN
        v_failed := true;
    END;
    PERFORM zbrain_test.assert(v_failed, 'contradiction_pair_canonicalized',
        'LEAST/GREATEST unique index must reject the reverse pair');
END
$$;

-- Lifecycle: illegal jump draft -> superseded (from an active claim we use a new draft).
DO $$
DECLARE
    v_claim uuid;
    v_failed boolean := false;
BEGIN
    INSERT INTO public.claims (org_id, claim_key, lifecycle_status, is_sample_data)
    VALUES ('10000000-0000-4000-a000-000000000001', 'TST-001', 'draft', true)
    RETURNING id INTO v_claim;

    BEGIN
        UPDATE public.claims SET lifecycle_status = 'superseded' WHERE id = v_claim;
    EXCEPTION WHEN check_violation THEN
        v_failed := true;
    END;

    PERFORM zbrain_test.assert(v_failed, 'illegal_lifecycle_rejected',
        'draft -> superseded is not a legal transition');

    UPDATE public.claims SET lifecycle_status = 'proposed' WHERE id = v_claim;
    UPDATE public.claims SET lifecycle_status = 'active' WHERE id = v_claim;

    PERFORM zbrain_test.assert(
        (SELECT count(*) FROM public.claim_lifecycle_events WHERE claim_id = v_claim) >= 2,
        'lifecycle_events_recorded',
        'Each legal transition must append claim_lifecycle_events'
    );

    DELETE FROM public.claims WHERE id = v_claim;
END
$$;

SELECT zbrain_test.assert(
    EXISTS (SELECT 1 FROM public.blast_radius('30000000-0000-4000-a000-000000000002', 4)
            WHERE claim_id = '30000000-0000-4000-a000-000000000003'),
    'blast_radius_reaches_hybrid_rule',
    'PTO-002 should impact HYB-001'
);
