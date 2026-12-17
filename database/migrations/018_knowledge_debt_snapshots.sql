-- Z-Brain 018: historical knowledge-debt snapshots (new table only)

CREATE TABLE IF NOT EXISTS public.knowledge_debt_snapshots (
    id                              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    captured_at                     timestamptz NOT NULL DEFAULT now(),
    overall_score                   numeric(8,4) NOT NULL CHECK (overall_score >= 0),
    score_breakdown                 jsonb NOT NULL DEFAULT '{}'::jsonb,
    open_contradiction_count        integer NOT NULL DEFAULT 0 CHECK (open_contradiction_count >= 0),
    stale_claim_count               integer NOT NULL DEFAULT 0 CHECK (stale_claim_count >= 0),
    missing_evidence_count          integer NOT NULL DEFAULT 0 CHECK (missing_evidence_count >= 0),
    coverage_gap_count              integer NOT NULL DEFAULT 0 CHECK (coverage_gap_count >= 0),
    undocumented_decision_count     integer NOT NULL DEFAULT 0 CHECK (undocumented_decision_count >= 0),
    expired_policy_count            integer NOT NULL DEFAULT 0 CHECK (expired_policy_count >= 0),
    notes                           text,
    created_by                      uuid REFERENCES public.profiles (id) ON DELETE SET NULL,
    created_at                      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS knowledge_debt_snapshots_org_time_idx
    ON public.knowledge_debt_snapshots (org_id, captured_at DESC);

COMMENT ON TABLE public.knowledge_debt_snapshots IS
    'Point-in-time debt scores. score_breakdown is explainable JSON, e.g. {"unresolved_contradiction": 12.5, "coverage_gap": 4.0}.';

ALTER TABLE public.knowledge_debt_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_debt_snapshots FORCE ROW LEVEL SECURITY;

DO $$ BEGIN
    CREATE POLICY knowledge_debt_snapshots_tenant_select
        ON public.knowledge_debt_snapshots
        FOR SELECT TO authenticated
        USING (public.is_org_member(org_id));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY knowledge_debt_snapshots_tenant_insert
        ON public.knowledge_debt_snapshots
        FOR INSERT TO authenticated
        WITH CHECK (
            public.is_org_member(org_id)
            AND public.has_org_role(org_id, 'editor', 'admin', 'owner', 'reviewer')
        );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY knowledge_debt_snapshots_tenant_update
        ON public.knowledge_debt_snapshots
        FOR UPDATE TO authenticated
        USING (public.has_org_role(org_id, 'admin', 'owner'))
        WITH CHECK (public.has_org_role(org_id, 'admin', 'owner'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY knowledge_debt_snapshots_tenant_delete
        ON public.knowledge_debt_snapshots
        FOR DELETE TO authenticated
        USING (public.has_org_role(org_id, 'admin', 'owner'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.knowledge_debt_snapshots TO authenticated, service_role;
REVOKE ALL ON public.knowledge_debt_snapshots FROM anon;
