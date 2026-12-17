-- Z-Brain 019: append-only audit logs (new table only)
-- No UPDATE/DELETE policies for authenticated. A trigger blocks mutations.

CREATE TABLE IF NOT EXISTS public.audit_logs (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE RESTRICT,
    actor_id        uuid REFERENCES public.profiles (id) ON DELETE SET NULL,
    action          text NOT NULL CHECK (length(btrim(action)) BETWEEN 1 AND 80),
    entity_type     text NOT NULL CHECK (entity_type IN (
                        'document',
                        'document_version',
                        'claim',
                        'claim_version',
                        'contradiction',
                        'contradiction_review',
                        'organization_member',
                        'simulation',
                        'decision',
                        'interview',
                        'knowledge_debt_snapshot',
                        'other'
                    )),
    entity_id       uuid,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_logs_org_time_idx
    ON public.audit_logs (org_id, created_at DESC);

CREATE INDEX IF NOT EXISTS audit_logs_entity_idx
    ON public.audit_logs (org_id, entity_type, entity_id);

COMMENT ON TABLE public.audit_logs IS
    'Append-only record of document uploads, claim changes, reviews, role changes, simulation approvals.';

CREATE OR REPLACE FUNCTION public.prevent_audit_log_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only'
        USING ERRCODE = 'read_only_sql_transaction';
END;
$$;

DO $$ BEGIN
    CREATE TRIGGER trg_audit_logs_no_update
        BEFORE UPDATE ON public.audit_logs
        FOR EACH ROW EXECUTE FUNCTION public.prevent_audit_log_mutation();
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TRIGGER trg_audit_logs_no_delete
        BEFORE DELETE ON public.audit_logs
        FOR EACH ROW EXECUTE FUNCTION public.prevent_audit_log_mutation();
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs FORCE ROW LEVEL SECURITY;

DO $$ BEGIN
    CREATE POLICY audit_logs_tenant_select
        ON public.audit_logs
        FOR SELECT TO authenticated
        USING (public.is_org_member(org_id));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY audit_logs_tenant_insert
        ON public.audit_logs
        FOR INSERT TO authenticated
        WITH CHECK (
            public.is_org_member(org_id)
            AND (
                actor_id IS NULL
                OR actor_id = public.current_user_id()
                OR public.has_org_role(org_id, 'admin', 'owner')
            )
        );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT SELECT, INSERT ON public.audit_logs TO authenticated, service_role;
REVOKE UPDATE, DELETE ON public.audit_logs FROM authenticated, anon;
REVOKE ALL ON public.audit_logs FROM anon;
