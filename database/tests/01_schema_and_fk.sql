-- Tables exist, FKs exist, required extensions exist.

SELECT zbrain_test.assert(
    EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector'),
    'extension_vector',
    'pgvector must be installed'
);

SELECT zbrain_test.assert(
    EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgcrypto'),
    'extension_pgcrypto',
    'pgcrypto must be installed'
);

SELECT zbrain_test.assert(
    (
        SELECT count(*) = 32
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name IN (
            'organizations','profiles','organization_members',
            'documents','document_versions','document_chunks','ingestion_jobs',
            'claims','claim_versions','claim_lifecycle_transitions','claim_lifecycle_events',
            'topics','claim_topics','evidence_spans','embeddings',
            'contradictions','contradiction_reviews','claim_dependencies',
            'decisions','decision_links','simulations','simulation_changes','simulation_impacts',
            'knowledge_queries','knowledge_answers','answer_citations','feedback_events',
            'knowledge_gaps','knowledge_debt_items','gap_interviews',
            'interview_questions','interview_responses'
          )
    ),
    'all_core_tables_exist',
    'Expected 32 public knowledge tables'
);

SELECT zbrain_test.assert(
    (
        SELECT count(*) >= 25
        FROM information_schema.table_constraints
        WHERE table_schema = 'public'
          AND constraint_type = 'FOREIGN KEY'
    ),
    'foreign_keys_present',
    'Expected at least 25 foreign keys'
);

-- Sample seed landed
SELECT zbrain_test.assert(
    (SELECT count(*) FROM public.organizations WHERE slug IN ('northstar-logistics', 'cedar-health')) = 2,
    'sample_orgs_seeded',
    'Both SAMPLE organizations must exist'
);
