-- Z-Brain Hosted Supabase Explicit Grants (replaces schema-wide ALL TABLES grants in 012_rls.sql)
-- Apply on hosted Supabase instead of lines 7-16 of 012_rls.sql.
-- Covers all 34 Z-Brain tables and revokes all table privileges from both PUBLIC and anon.

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;

-- 1) Standard read/write Z-Brain tables (32 tables: 004-011 + 018)
-- Row Level Security policies enforce org membership and member_role restrictions.
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    public.organizations,
    public.profiles,
    public.organization_members,
    public.documents,
    public.document_versions,
    public.document_chunks,
    public.ingestion_jobs,
    public.claims,
    public.claim_versions,
    public.claim_lifecycle_events,
    public.topics,
    public.claim_topics,
    public.evidence_spans,
    public.embeddings,
    public.contradictions,
    public.contradiction_reviews,
    public.claim_dependencies,
    public.decisions,
    public.decision_links,
    public.simulations,
    public.simulation_changes,
    public.simulation_impacts,
    public.knowledge_queries,
    public.knowledge_answers,
    public.answer_citations,
    public.feedback_events,
    public.knowledge_gaps,
    public.knowledge_debt_items,
    public.gap_interviews,
    public.interview_questions,
    public.interview_responses,
    public.knowledge_debt_snapshots,
    public.organization_invitations
TO authenticated, service_role;

-- 2) Reference catalog table (1 table: 006) — read-only for authenticated
GRANT SELECT ON TABLE public.claim_lifecycle_transitions TO authenticated, service_role;
REVOKE INSERT, UPDATE, DELETE ON TABLE public.claim_lifecycle_transitions FROM authenticated;

-- 3) Append-only audit table (1 table: 019) — select + insert only
GRANT SELECT, INSERT ON TABLE public.audit_logs TO authenticated, service_role;
REVOKE UPDATE, DELETE ON TABLE public.audit_logs FROM authenticated;

-- 4) Explicit PUBLIC and anon lock-down across all 34 tables
REVOKE ALL ON TABLE
    public.organizations,
    public.profiles,
    public.organization_members,
    public.documents,
    public.document_versions,
    public.document_chunks,
    public.ingestion_jobs,
    public.claims,
    public.claim_versions,
    public.claim_lifecycle_transitions,
    public.claim_lifecycle_events,
    public.topics,
    public.claim_topics,
    public.evidence_spans,
    public.embeddings,
    public.contradictions,
    public.contradiction_reviews,
    public.claim_dependencies,
    public.decisions,
    public.decision_links,
    public.simulations,
    public.simulation_changes,
    public.simulation_impacts,
    public.knowledge_queries,
    public.knowledge_answers,
    public.answer_citations,
    public.feedback_events,
    public.knowledge_gaps,
    public.knowledge_debt_items,
    public.gap_interviews,
    public.interview_questions,
    public.interview_responses,
    public.knowledge_debt_snapshots,
    public.audit_logs,
    public.organization_invitations
FROM PUBLIC, anon;

-- 5) Callable function execute grants
GRANT EXECUTE ON FUNCTION
    public.current_user_id(),
    public.is_org_member(uuid),
    public.org_role(uuid),
    public.has_org_role(uuid, public.member_role[]),
    public.claim_version_as_of(uuid, timestamptz),
    public.sha256_hex(text),
    public.blast_radius(uuid, integer)
TO authenticated, service_role;
