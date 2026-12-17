-- Z-Brain 012: Row Level Security — organization isolation
-- authenticated users see only rows for organizations they belong to.
-- service_role bypasses RLS (Supabase). Never expose that key to the client.

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated, service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO authenticated, service_role;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO authenticated, service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO authenticated, service_role;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon;

-- Membership is visible to the user; inserts of new members are limited to owners/admins.
ALTER TABLE public.organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_members FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS org_members_select ON public.organization_members;
CREATE POLICY org_members_select ON public.organization_members
    FOR SELECT TO authenticated
    USING (
        user_id = public.current_user_id()
        OR public.is_org_member(org_id)
    );

DROP POLICY IF EXISTS org_members_insert ON public.organization_members;
CREATE POLICY org_members_insert ON public.organization_members
    FOR INSERT TO authenticated
    WITH CHECK (
        public.has_org_role(org_id, 'owner', 'admin')
        OR (
            user_id = public.current_user_id()
            AND NOT EXISTS (
                SELECT 1 FROM public.organization_members m WHERE m.org_id = organization_members.org_id
            )
        )
    );

DROP POLICY IF EXISTS org_members_update ON public.organization_members;
CREATE POLICY org_members_update ON public.organization_members
    FOR UPDATE TO authenticated
    USING (public.has_org_role(org_id, 'owner', 'admin'))
    WITH CHECK (public.has_org_role(org_id, 'owner', 'admin'));

DROP POLICY IF EXISTS org_members_delete ON public.organization_members;
CREATE POLICY org_members_delete ON public.organization_members
    FOR DELETE TO authenticated
    USING (public.has_org_role(org_id, 'owner', 'admin'));

ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organizations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS organizations_select ON public.organizations;
CREATE POLICY organizations_select ON public.organizations
    FOR SELECT TO authenticated
    USING (public.is_org_member(id));

DROP POLICY IF EXISTS organizations_insert ON public.organizations;
CREATE POLICY organizations_insert ON public.organizations
    FOR INSERT TO authenticated
    WITH CHECK (true);

DROP POLICY IF EXISTS organizations_update ON public.organizations;
CREATE POLICY organizations_update ON public.organizations
    FOR UPDATE TO authenticated
    USING (public.has_org_role(id, 'owner', 'admin'))
    WITH CHECK (public.has_org_role(id, 'owner', 'admin'));

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS profiles_select ON public.profiles;
CREATE POLICY profiles_select ON public.profiles
    FOR SELECT TO authenticated
    USING (
        id = public.current_user_id()
        OR EXISTS (
            SELECT 1
            FROM public.organization_members mine
            JOIN public.organization_members theirs
              ON theirs.org_id = mine.org_id
            WHERE mine.user_id = public.current_user_id()
              AND theirs.user_id = profiles.id
        )
    );

DROP POLICY IF EXISTS profiles_update ON public.profiles;
CREATE POLICY profiles_update ON public.profiles
    FOR UPDATE TO authenticated
    USING (id = public.current_user_id())
    WITH CHECK (id = public.current_user_id());

DROP POLICY IF EXISTS profiles_insert ON public.profiles;
CREATE POLICY profiles_insert ON public.profiles
    FOR INSERT TO authenticated
    WITH CHECK (id = public.current_user_id());

-- Helper: standard org isolation policies for a tenant table.
-- Applied below to every table that has org_id.

DO $$
DECLARE
    t text;
    tables text[] := ARRAY[
        'documents',
        'document_versions',
        'document_chunks',
        'ingestion_jobs',
        'claims',
        'claim_versions',
        'claim_lifecycle_events',
        'topics',
        'claim_topics',
        'evidence_spans',
        'embeddings',
        'contradictions',
        'contradiction_reviews',
        'claim_dependencies',
        'decisions',
        'decision_links',
        'simulations',
        'simulation_changes',
        'simulation_impacts',
        'knowledge_queries',
        'knowledge_answers',
        'answer_citations',
        'feedback_events',
        'knowledge_gaps',
        'knowledge_debt_items',
        'gap_interviews',
        'interview_questions',
        'interview_responses'
    ];
    write_roles text := 'editor, admin, owner';
BEGIN
    FOREACH t IN ARRAY tables LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);

        EXECUTE format('DROP POLICY IF EXISTS %I_tenant_select ON public.%I', t, t);
        EXECUTE format(
            'CREATE POLICY %I_tenant_select ON public.%I FOR SELECT TO authenticated USING (public.is_org_member(org_id))',
            t, t
        );

        EXECUTE format('DROP POLICY IF EXISTS %I_tenant_insert ON public.%I', t, t);
        EXECUTE format(
            $p$CREATE POLICY %I_tenant_insert ON public.%I
                 FOR INSERT TO authenticated
                 WITH CHECK (
                    public.is_org_member(org_id)
                    AND public.has_org_role(org_id, 'editor', 'admin', 'owner', 'reviewer')
                 )$p$,
            t, t
        );

        EXECUTE format('DROP POLICY IF EXISTS %I_tenant_update ON public.%I', t, t);
        EXECUTE format(
            $p$CREATE POLICY %I_tenant_update ON public.%I
                 FOR UPDATE TO authenticated
                 USING (public.has_org_role(org_id, 'editor', 'admin', 'owner'))
                 WITH CHECK (public.has_org_role(org_id, 'editor', 'admin', 'owner'))$p$,
            t, t
        );

        EXECUTE format('DROP POLICY IF EXISTS %I_tenant_delete ON public.%I', t, t);
        EXECUTE format(
            $p$CREATE POLICY %I_tenant_delete ON public.%I
                 FOR DELETE TO authenticated
                 USING (public.has_org_role(org_id, 'admin', 'owner'))$p$,
            t, t
        );
    END LOOP;
END
$$;

-- Reviewers may insert contradiction reviews even if not editors.
DROP POLICY IF EXISTS contradiction_reviews_tenant_insert ON public.contradiction_reviews;
CREATE POLICY contradiction_reviews_tenant_insert ON public.contradiction_reviews
    FOR INSERT TO authenticated
    WITH CHECK (public.has_org_role(org_id, 'reviewer', 'editor', 'admin', 'owner'));

-- Lifecycle transition catalog is reference data: readable by members via a dedicated grant.
ALTER TABLE public.claim_lifecycle_transitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_lifecycle_transitions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS lifecycle_transitions_read ON public.claim_lifecycle_transitions;
CREATE POLICY lifecycle_transitions_read ON public.claim_lifecycle_transitions
    FOR SELECT TO authenticated
    USING (true);
