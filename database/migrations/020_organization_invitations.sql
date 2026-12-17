-- Z-Brain 020: organization invitations (additive, non-destructive)
-- Enables secure invitation of both existing and not-yet-registered users
-- without inserting arbitrary emails into organization_members.

CREATE TABLE IF NOT EXISTS public.organization_invitations (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    email           text NOT NULL CHECK (position('@' IN email) > 1),
    role            public.member_role NOT NULL DEFAULT 'viewer',
    token_hash      text NOT NULL CHECK (token_hash ~ '^[a-f0-9]{64}$'),
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
    invited_by      uuid REFERENCES public.profiles (id) ON DELETE SET NULL,
    accepted_by     uuid REFERENCES public.profiles (id) ON DELETE SET NULL,
    expires_at      timestamptz NOT NULL DEFAULT (now() + interval '7 days'),
    accepted_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS org_invitations_token_hash_uidx
    ON public.organization_invitations (token_hash);

CREATE UNIQUE INDEX IF NOT EXISTS org_invitations_pending_email_uidx
    ON public.organization_invitations (org_id, lower(email))
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS org_invitations_org_status_idx
    ON public.organization_invitations (org_id, status);

CREATE INDEX IF NOT EXISTS org_invitations_email_pending_idx
    ON public.organization_invitations (lower(email))
    WHERE status = 'pending';

COMMENT ON TABLE public.organization_invitations IS
    'Pending and historical organization invitations with SHA-256 token hashes.';

ALTER TABLE public.organization_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitations FORCE ROW LEVEL SECURITY;

DO $$ BEGIN
    CREATE POLICY org_invitations_select
        ON public.organization_invitations
        FOR SELECT TO authenticated
        USING (
            public.has_org_role(org_id, 'owner', 'admin')
            OR (
                status = 'pending'
                AND lower(email) = lower(
                    COALESCE(
                        NULLIF(current_setting('request.jwt.claim.email', true), ''),
                        auth.jwt() ->> 'email',
                        ''
                    )
                )
            )
        );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY org_invitations_insert
        ON public.organization_invitations
        FOR INSERT TO authenticated
        WITH CHECK (public.has_org_role(org_id, 'owner', 'admin'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY org_invitations_update
        ON public.organization_invitations
        FOR UPDATE TO authenticated
        USING (public.has_org_role(org_id, 'owner', 'admin'))
        WITH CHECK (public.has_org_role(org_id, 'owner', 'admin'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE POLICY org_invitations_delete
        ON public.organization_invitations
        FOR DELETE TO authenticated
        USING (public.has_org_role(org_id, 'owner', 'admin'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.organization_invitations TO authenticated, service_role;
REVOKE ALL ON TABLE public.organization_invitations FROM PUBLIC, anon;
