-- SAMPLE DATA ONLY. Not a real company. Safe to delete with:
-- DELETE FROM organizations WHERE slug IN ('northstar-logistics', 'cedar-health');

BEGIN;

SET CONSTRAINTS ALL DEFERRED;

INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES
    ('00000000-0000-4000-a000-000000000001', 'alice@northstar.example',
     '{"full_name":"Alice Rao"}'::jsonb),
    ('00000000-0000-4000-a000-000000000002', 'bob@northstar.example',
     '{"full_name":"Bob Menon"}'::jsonb),
    ('00000000-0000-4000-a000-000000000003', 'cara@cedar.example',
     '{"full_name":"Cara Singh"}'::jsonb)
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.organizations (id, name, slug, description) VALUES
    ('10000000-0000-4000-a000-000000000001',
     'Northstar Logistics Pvt Ltd (SAMPLE)',
     'northstar-logistics',
     'SAMPLE DATA: fictional freight company used for Z-Brain database tests.'),
    ('10000000-0000-4000-a000-000000000002',
     'Cedar Health Clinics (SAMPLE)',
     'cedar-health',
     'SAMPLE DATA: second tenant used to prove organization isolation.')
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.organization_members (org_id, user_id, role) VALUES
    ('10000000-0000-4000-a000-000000000001', '00000000-0000-4000-a000-000000000001', 'owner'),
    ('10000000-0000-4000-a000-000000000001', '00000000-0000-4000-a000-000000000002', 'editor'),
    ('10000000-0000-4000-a000-000000000002', '00000000-0000-4000-a000-000000000003', 'owner')
ON CONFLICT (org_id, user_id) DO NOTHING;

-- ---------- Northstar documents ----------
INSERT INTO public.documents (
    id, org_id, title, source_type, content_sha256, status, is_sample_data, ingested_at, created_by
) VALUES
    ('20000000-0000-4000-a000-000000000001',
     '10000000-0000-4000-a000-000000000001',
     'Employee Leave Policy 2024 (SAMPLE)',
     'policy',
     public.sha256_hex('SAMPLE leave policy 2024 v1'),
     'ready', true, timestamptz '2024-01-15 09:00+00',
     '00000000-0000-4000-a000-000000000001'),
    ('20000000-0000-4000-a000-000000000002',
     '10000000-0000-4000-a000-000000000001',
     'Employee Leave Policy 2025 (SAMPLE)',
     'policy',
     public.sha256_hex('SAMPLE leave policy 2025 v1'),
     'ready', true, timestamptz '2025-01-10 09:00+00',
     '00000000-0000-4000-a000-000000000001'),
    ('20000000-0000-4000-a000-000000000003',
     '10000000-0000-4000-a000-000000000001',
     'Hybrid Work Board Memo (SAMPLE)',
     'minutes',
     public.sha256_hex('SAMPLE hybrid work memo v1'),
     'ready', true, timestamptz '2024-06-01 09:00+00',
     '00000000-0000-4000-a000-000000000002'),
    ('20000000-0000-4000-a000-000000000101',
     '10000000-0000-4000-a000-000000000002',
     'Cedar Clinic Visiting Hours (SAMPLE)',
     'policy',
     public.sha256_hex('SAMPLE cedar visiting hours v1'),
     'ready', true, timestamptz '2024-03-01 09:00+00',
     '00000000-0000-4000-a000-000000000003');

INSERT INTO public.document_versions (
    id, org_id, document_id, version_number, content_sha256, mime_type,
    extracted_text, valid_from, valid_until, created_by
) VALUES
    ('21000000-0000-4000-a000-000000000001',
     '10000000-0000-4000-a000-000000000001',
     '20000000-0000-4000-a000-000000000001',
     1,
     public.sha256_hex('SAMPLE leave policy 2024 v1'),
     'text/plain',
     'Northstar Logistics Pvt Ltd — SAMPLE DATA — Employee Leave Policy 2024. Full-time employees receive 18 days of paid time off per calendar year. Unused days expire on 31 December.',
     timestamptz '2024-01-15 00:00+00',
     timestamptz '2025-01-10 00:00+00',
     '00000000-0000-4000-a000-000000000001'),
    ('21000000-0000-4000-a000-000000000002',
     '10000000-0000-4000-a000-000000000001',
     '20000000-0000-4000-a000-000000000002',
     1,
     public.sha256_hex('SAMPLE leave policy 2025 v1'),
     'text/plain',
     'Northstar Logistics Pvt Ltd — SAMPLE DATA — Employee Leave Policy 2025. Full-time employees receive 24 days of paid time off per calendar year. Up to 5 unused days may be carried forward.',
     timestamptz '2025-01-10 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000001'),
    ('21000000-0000-4000-a000-000000000003',
     '10000000-0000-4000-a000-000000000001',
     '20000000-0000-4000-a000-000000000003',
     1,
     public.sha256_hex('SAMPLE hybrid work memo v1'),
     'text/plain',
     'Northstar Logistics Pvt Ltd — SAMPLE DATA — Board memo. Warehouse staff must work at least 3 office days per week. Hybrid work does not apply to night-shift loaders.',
     timestamptz '2024-06-01 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000002'),
    ('21000000-0000-4000-a000-000000000101',
     '10000000-0000-4000-a000-000000000002',
     '20000000-0000-4000-a000-000000000101',
     1,
     public.sha256_hex('SAMPLE cedar visiting hours v1'),
     'text/plain',
     'Cedar Health Clinics — SAMPLE DATA — Visiting hours are 16:00 to 19:00 daily.',
     timestamptz '2024-03-01 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000003');

UPDATE public.documents d
   SET current_version_id = v.id
  FROM public.document_versions v
 WHERE v.document_id = d.id
   AND v.version_number = 1;

INSERT INTO public.document_chunks (
    id, org_id, document_version_id, chunk_index, content, char_start, char_end, page_number
)
SELECT
    gen_random_uuid(),
    v.org_id,
    v.id,
    0,
    v.extracted_text,
    0,
    length(v.extracted_text),
    1
FROM public.document_versions v
WHERE v.id IN (
    '21000000-0000-4000-a000-000000000001',
    '21000000-0000-4000-a000-000000000002',
    '21000000-0000-4000-a000-000000000003',
    '21000000-0000-4000-a000-000000000101'
);

INSERT INTO public.ingestion_jobs (org_id, document_id, status, started_at, finished_at, created_by)
SELECT org_id, id, 'succeeded', ingested_at, ingested_at, created_by
FROM public.documents
WHERE is_sample_data;

-- ---------- Claims ----------
INSERT INTO public.claims (
    id, org_id, claim_key, lifecycle_status, is_sample_data, created_by
) VALUES
    ('30000000-0000-4000-a000-000000000001',
     '10000000-0000-4000-a000-000000000001', 'PTO-001', 'superseded', true,
     '00000000-0000-4000-a000-000000000001'),
    ('30000000-0000-4000-a000-000000000002',
     '10000000-0000-4000-a000-000000000001', 'PTO-002', 'active', true,
     '00000000-0000-4000-a000-000000000001'),
    ('30000000-0000-4000-a000-000000000003',
     '10000000-0000-4000-a000-000000000001', 'HYB-001', 'active', true,
     '00000000-0000-4000-a000-000000000002'),
    ('30000000-0000-4000-a000-000000000004',
     '10000000-0000-4000-a000-000000000001', 'HYB-002', 'active', true,
     '00000000-0000-4000-a000-000000000002'),
    ('30000000-0000-4000-a000-000000000101',
     '10000000-0000-4000-a000-000000000002', 'VIS-001', 'active', true,
     '00000000-0000-4000-a000-000000000003');

INSERT INTO public.claim_versions (
    id, org_id, claim_id, version_number, statement, claim_kind, confidence,
    valid_from, valid_until, created_by
) VALUES
    ('31000000-0000-4000-a000-000000000001',
     '10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000001',
     1,
     'Full-time Northstar employees receive 18 days of paid time off per calendar year. (SAMPLE)',
     'policy', 0.920,
     timestamptz '2024-01-15 00:00+00',
     timestamptz '2025-01-10 00:00+00',
     '00000000-0000-4000-a000-000000000001'),
    ('31000000-0000-4000-a000-000000000002',
     '10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000002',
     1,
     'Full-time Northstar employees receive 24 days of paid time off per calendar year. (SAMPLE)',
     'policy', 0.940,
     timestamptz '2025-01-10 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000001'),
    ('31000000-0000-4000-a000-000000000003',
     '10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000003',
     1,
     'Warehouse staff must work at least 3 office days per week. (SAMPLE)',
     'policy', 0.880,
     timestamptz '2024-06-01 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000002'),
    ('31000000-0000-4000-a000-000000000004',
     '10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000004',
     1,
     'Hybrid work does not apply to night-shift loaders. (SAMPLE)',
     'policy', 0.900,
     timestamptz '2024-06-01 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000002'),
    ('31000000-0000-4000-a000-000000000101',
     '10000000-0000-4000-a000-000000000002',
     '30000000-0000-4000-a000-000000000101',
     1,
     'Cedar clinic visiting hours are 16:00 to 19:00 daily. (SAMPLE)',
     'policy', 0.950,
     timestamptz '2024-03-01 00:00+00',
     NULL,
     '00000000-0000-4000-a000-000000000003');

UPDATE public.claims c
   SET current_version_id = v.id
  FROM public.claim_versions v
 WHERE v.claim_id = c.id
   AND v.version_number = 1;

INSERT INTO public.claim_lifecycle_events (org_id, claim_id, from_status, to_status, reason, actor_id, occurred_at)
VALUES
    ('10000000-0000-4000-a000-000000000001', '30000000-0000-4000-a000-000000000001',
     'draft', 'proposed', 'SAMPLE seed', '00000000-0000-4000-a000-000000000001', '2024-01-15 10:00+00'),
    ('10000000-0000-4000-a000-000000000001', '30000000-0000-4000-a000-000000000001',
     'proposed', 'active', 'SAMPLE seed', '00000000-0000-4000-a000-000000000001', '2024-01-16 10:00+00'),
    ('10000000-0000-4000-a000-000000000001', '30000000-0000-4000-a000-000000000001',
     'active', 'superseded', 'SAMPLE replaced by 2025 policy',
     '00000000-0000-4000-a000-000000000001', '2025-01-10 10:00+00');

INSERT INTO public.topics (id, org_id, name) VALUES
    ('40000000-0000-4000-a000-000000000001', '10000000-0000-4000-a000-000000000001', 'Leave'),
    ('40000000-0000-4000-a000-000000000002', '10000000-0000-4000-a000-000000000001', 'Workplace')
ON CONFLICT DO NOTHING;

INSERT INTO public.claim_topics (claim_id, topic_id, org_id) VALUES
    ('30000000-0000-4000-a000-000000000001', '40000000-0000-4000-a000-000000000001', '10000000-0000-4000-a000-000000000001'),
    ('30000000-0000-4000-a000-000000000002', '40000000-0000-4000-a000-000000000001', '10000000-0000-4000-a000-000000000001'),
    ('30000000-0000-4000-a000-000000000003', '40000000-0000-4000-a000-000000000002', '10000000-0000-4000-a000-000000000001'),
    ('30000000-0000-4000-a000-000000000004', '40000000-0000-4000-a000-000000000002', '10000000-0000-4000-a000-000000000001');

-- Evidence (integrity trigger computes hash and offset check)
INSERT INTO public.evidence_spans (
    org_id, claim_version_id, document_version_id, char_start, char_end, excerpt, excerpt_sha256, locator
)
SELECT
    v.org_id,
    '31000000-0000-4000-a000-000000000001',
    v.id,
    strpos(v.extracted_text, 'Full-time employees receive 18 days of paid time off per calendar year.') - 1,
    strpos(v.extracted_text, 'Full-time employees receive 18 days of paid time off per calendar year.') - 1
        + length('Full-time employees receive 18 days of paid time off per calendar year.'),
    'Full-time employees receive 18 days of paid time off per calendar year.',
    public.sha256_hex('Full-time employees receive 18 days of paid time off per calendar year.'),
    'p.1'
FROM public.document_versions v
WHERE v.id = '21000000-0000-4000-a000-000000000001';

INSERT INTO public.evidence_spans (
    org_id, claim_version_id, document_version_id, char_start, char_end, excerpt, excerpt_sha256, locator
)
SELECT
    v.org_id,
    '31000000-0000-4000-a000-000000000002',
    v.id,
    strpos(v.extracted_text, 'Full-time employees receive 24 days of paid time off per calendar year.') - 1,
    strpos(v.extracted_text, 'Full-time employees receive 24 days of paid time off per calendar year.') - 1
        + length('Full-time employees receive 24 days of paid time off per calendar year.'),
    'Full-time employees receive 24 days of paid time off per calendar year.',
    public.sha256_hex('Full-time employees receive 24 days of paid time off per calendar year.'),
    'p.1'
FROM public.document_versions v
WHERE v.id = '21000000-0000-4000-a000-000000000002';

INSERT INTO public.contradictions (
    id, org_id, claim_version_a_id, claim_version_b_id, description, severity, status, detection_method, created_by
) VALUES (
    '50000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    '31000000-0000-4000-a000-000000000001',
    '31000000-0000-4000-a000-000000000002',
    'SAMPLE: 18-day PTO (2024) conflicts with 24-day PTO (2025) if both are treated as current.',
    'high',
    'open',
    'rule',
    '00000000-0000-4000-a000-000000000001'
);

INSERT INTO public.claim_dependencies (
    org_id, from_claim_id, to_claim_id, dependency_type, notes
) VALUES
    ('10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000003',
     '30000000-0000-4000-a000-000000000004',
     'constrains',
     'SAMPLE: night-shift exception constrains hybrid office-day rule.'),
    ('10000000-0000-4000-a000-000000000001',
     '30000000-0000-4000-a000-000000000002',
     '30000000-0000-4000-a000-000000000003',
     'impacts',
     'SAMPLE: PTO policy changes affect warehouse staffing under hybrid rules.');

INSERT INTO public.decisions (
    id, org_id, title, rationale, decision_type, status, decided_at, decided_by, created_by
) VALUES (
    '60000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    'Adopt 2025 leave policy (SAMPLE)',
    'SAMPLE: Board adopted the 24-day PTO schedule.',
    'policy',
    'approved',
    timestamptz '2025-01-08 00:00+00',
    '00000000-0000-4000-a000-000000000001',
    '00000000-0000-4000-a000-000000000001'
);

INSERT INTO public.decision_links (org_id, decision_id, entity_type, entity_id, relation) VALUES
    ('10000000-0000-4000-a000-000000000001', '60000000-0000-4000-a000-000000000001',
     'claim', '30000000-0000-4000-a000-000000000002', 'implements'),
    ('10000000-0000-4000-a000-000000000001', '60000000-0000-4000-a000-000000000001',
     'claim', '30000000-0000-4000-a000-000000000001', 'supersedes');

INSERT INTO public.simulations (id, org_id, name, description, status, baseline_as_of, created_by, completed_at)
VALUES (
    '70000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    'SAMPLE: retire hybrid office-day rule',
    'What breaks if HYB-001 is retired?',
    'completed',
    timestamptz '2025-06-01 00:00+00',
    '00000000-0000-4000-a000-000000000001',
    timestamptz '2025-06-01 01:00+00'
);

INSERT INTO public.simulation_changes (org_id, simulation_id, action, claim_id, payload, sort_order)
VALUES (
    '10000000-0000-4000-a000-000000000001',
    '70000000-0000-4000-a000-000000000001',
    'retire_claim',
    '30000000-0000-4000-a000-000000000003',
    '{"note":"SAMPLE hypothetical"}'::jsonb,
    1
);

INSERT INTO public.simulation_impacts (
    org_id, simulation_id, affected_claim_id, impact_severity, explanation
) VALUES (
    '10000000-0000-4000-a000-000000000001',
    '70000000-0000-4000-a000-000000000001',
    '30000000-0000-4000-a000-000000000004',
    'medium',
    'SAMPLE: night-shift exception becomes orphaned if the hybrid rule is retired.'
);

INSERT INTO public.knowledge_queries (id, org_id, question_text, as_of, asked_by)
VALUES (
    '80000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    'How many PTO days do full-time employees get? (SAMPLE query)',
    timestamptz '2025-03-01 00:00+00',
    '00000000-0000-4000-a000-000000000002'
);

INSERT INTO public.knowledge_answers (id, org_id, query_id, answer_text, confidence, has_disputes)
VALUES (
    '81000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    '80000000-0000-4000-a000-000000000001',
    'SAMPLE ANSWER: Current policy (2025) is 24 days. A 2024 document still states 18 days; that claim is superseded but the contradiction is open.',
    0.810,
    false
);

INSERT INTO public.answer_citations (org_id, answer_id, claim_version_id)
VALUES
    ('10000000-0000-4000-a000-000000000001',
     '81000000-0000-4000-a000-000000000001',
     '31000000-0000-4000-a000-000000000002'),
    ('10000000-0000-4000-a000-000000000001',
     '81000000-0000-4000-a000-000000000001',
     '31000000-0000-4000-a000-000000000001');

INSERT INTO public.feedback_events (
    org_id, target_type, target_id, rating, is_helpful, comment, created_by
) VALUES (
    '10000000-0000-4000-a000-000000000001',
    'answer',
    '81000000-0000-4000-a000-000000000001',
    4,
    true,
    'SAMPLE: mention the 2024/2025 change date more clearly.',
    '00000000-0000-4000-a000-000000000002'
);

INSERT INTO public.knowledge_gaps (id, org_id, title, description, status)
VALUES (
    '90000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    'Contractor PTO is undocumented (SAMPLE)',
    'No claim covers paid time off for contractors.',
    'open'
);

INSERT INTO public.knowledge_debt_items (
    org_id, debt_type, title, details, severity, status, contradiction_id, gap_id
) VALUES
    (
        '10000000-0000-4000-a000-000000000001',
        'unresolved_contradiction',
        'SAMPLE: PTO day-count contradiction still open',
        'PTO-001 vs PTO-002',
        'high',
        'open',
        '50000000-0000-4000-a000-000000000001',
        NULL
    ),
    (
        '10000000-0000-4000-a000-000000000001',
        'coverage_gap',
        'SAMPLE: contractor leave policy missing',
        'No source document for contractors.',
        'medium',
        'open',
        NULL,
        '90000000-0000-4000-a000-000000000001'
    );

INSERT INTO public.gap_interviews (
    id, org_id, gap_id, title, status, interviewee_id, interviewer_id, scheduled_at
) VALUES (
    '91000000-0000-4000-a000-000000000001',
    '10000000-0000-4000-a000-000000000001',
    '90000000-0000-4000-a000-000000000001',
    'SAMPLE interview: contractor leave with HR',
    'scheduled',
    '00000000-0000-4000-a000-000000000002',
    '00000000-0000-4000-a000-000000000001',
    timestamptz '2025-07-01 10:00+00'
);

INSERT INTO public.interview_questions (org_id, interview_id, gap_id, prompt, sort_order)
VALUES (
    '10000000-0000-4000-a000-000000000001',
    '91000000-0000-4000-a000-000000000001',
    '90000000-0000-4000-a000-000000000001',
    'SAMPLE: Do contractors receive paid time off, and where is that written?',
    1
);

INSERT INTO public.embeddings (org_id, owner_type, owner_id, model_name, embedding)
SELECT
    '10000000-0000-4000-a000-000000000001',
    'claim_version',
    v.id,
    'sample-test-model',
    (
        SELECT ARRAY(
            SELECT CASE
                WHEN g <= 8 THEN (ascii(substr(v.statement, g, 1))::float4 / 1000.0)
                ELSE ((v.version_number)::float4 / 1000.0)
            END
            FROM generate_series(1, 1536) g
        )
    )::vector(1536)
FROM public.claim_versions v
WHERE v.org_id = '10000000-0000-4000-a000-000000000001';

INSERT INTO public.embeddings (org_id, owner_type, owner_id, model_name, embedding)
SELECT
    '10000000-0000-4000-a000-000000000002',
    'claim_version',
    v.id,
    'sample-test-model',
    (
        SELECT ARRAY(
            SELECT 0.42::float4
            FROM generate_series(1, 1536) g
        )
    )::vector(1536)
FROM public.claim_versions v
WHERE v.org_id = '10000000-0000-4000-a000-000000000002';

COMMIT;
