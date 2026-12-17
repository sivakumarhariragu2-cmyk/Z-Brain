-- Z-Brain 006: structured claim ledger, versioning, lifecycle (capabilities 2, 6, 9)

CREATE TABLE IF NOT EXISTS public.claims (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    claim_key           text NOT NULL CHECK (claim_key ~ '^[A-Z]{2,8}-[0-9]{3,}$'),
    lifecycle_status    public.claim_lifecycle_status NOT NULL DEFAULT 'draft',
    current_version_id  uuid,
    is_sample_data      boolean NOT NULL DEFAULT false,
    created_by          uuid REFERENCES public.profiles (id),
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (org_id, claim_key)
);

COMMENT ON TABLE public.claims IS
    'Stable claim identity. The wording lives in claim_versions so history is preserved.';

CREATE TABLE IF NOT EXISTS public.claim_versions (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    claim_id                uuid NOT NULL REFERENCES public.claims (id) ON DELETE CASCADE,
    version_number          integer NOT NULL CHECK (version_number >= 1),
    statement               text NOT NULL CHECK (length(btrim(statement)) BETWEEN 1 AND 4000),
    claim_kind              public.claim_kind NOT NULL DEFAULT 'fact',
    confidence              numeric(4,3) NOT NULL DEFAULT 0.500
                            CHECK (confidence >= 0 AND confidence <= 1),
    valid_from              timestamptz NOT NULL DEFAULT now(),
    valid_until             timestamptz,
    supersedes_version_id   uuid REFERENCES public.claim_versions (id),
    created_by              uuid REFERENCES public.profiles (id),
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (claim_id, version_number),
    CHECK (valid_until IS NULL OR valid_until > valid_from)
);

ALTER TABLE public.claims
    DROP CONSTRAINT IF EXISTS claims_current_version_fk;
ALTER TABLE public.claims
    ADD CONSTRAINT claims_current_version_fk
    FOREIGN KEY (current_version_id)
    REFERENCES public.claim_versions (id)
    ON DELETE SET NULL
    DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE IF NOT EXISTS public.claim_lifecycle_transitions (
    from_status public.claim_lifecycle_status NOT NULL,
    to_status   public.claim_lifecycle_status NOT NULL,
    PRIMARY KEY (from_status, to_status)
);

INSERT INTO public.claim_lifecycle_transitions (from_status, to_status) VALUES
    ('draft', 'proposed'),
    ('draft', 'retired'),
    ('proposed', 'draft'),
    ('proposed', 'active'),
    ('proposed', 'retired'),
    ('active', 'disputed'),
    ('active', 'superseded'),
    ('active', 'retired'),
    ('disputed', 'active'),
    ('disputed', 'superseded'),
    ('disputed', 'retired'),
    ('superseded', 'retired')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS public.claim_lifecycle_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    claim_id        uuid NOT NULL REFERENCES public.claims (id) ON DELETE CASCADE,
    from_status     public.claim_lifecycle_status,
    to_status       public.claim_lifecycle_status NOT NULL,
    reason          text,
    actor_id        uuid REFERENCES public.profiles (id),
    occurred_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.topics (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    name        text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (org_id, name)
);

CREATE TABLE IF NOT EXISTS public.claim_topics (
    claim_id    uuid NOT NULL REFERENCES public.claims (id) ON DELETE CASCADE,
    topic_id    uuid NOT NULL REFERENCES public.topics (id) ON DELETE CASCADE,
    org_id      uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    PRIMARY KEY (claim_id, topic_id)
);

CREATE INDEX IF NOT EXISTS claims_org_status_idx ON public.claims (org_id, lifecycle_status);
CREATE INDEX IF NOT EXISTS claim_versions_org_claim_idx ON public.claim_versions (org_id, claim_id);
CREATE INDEX IF NOT EXISTS claim_versions_valid_idx
    ON public.claim_versions (claim_id, valid_from, valid_until);
CREATE INDEX IF NOT EXISTS claim_versions_statement_trgm_idx
    ON public.claim_versions USING gin (statement gin_trgm_ops);
CREATE INDEX IF NOT EXISTS claim_lifecycle_events_claim_idx
    ON public.claim_lifecycle_events (claim_id, occurred_at);

CREATE OR REPLACE FUNCTION public.enforce_claim_lifecycle()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
        IF NOT EXISTS (
            SELECT 1
            FROM public.claim_lifecycle_transitions t
            WHERE t.from_status = OLD.lifecycle_status
              AND t.to_status = NEW.lifecycle_status
        ) THEN
            RAISE EXCEPTION 'Illegal claim lifecycle transition: % -> %',
                OLD.lifecycle_status, NEW.lifecycle_status
                USING ERRCODE = 'check_violation';
        END IF;

        INSERT INTO public.claim_lifecycle_events (
            org_id, claim_id, from_status, to_status, reason, actor_id
        ) VALUES (
            NEW.org_id,
            NEW.id,
            OLD.lifecycle_status,
            NEW.lifecycle_status,
            COALESCE(NEW.updated_at::text, 'status change'),
            public.current_user_id()
        );
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_claims_lifecycle ON public.claims;
CREATE TRIGGER trg_claims_lifecycle
    BEFORE UPDATE ON public.claims
    FOR EACH ROW EXECUTE FUNCTION public.enforce_claim_lifecycle();

DROP TRIGGER IF EXISTS trg_claims_updated_at ON public.claims;
CREATE TRIGGER trg_claims_updated_at
    BEFORE UPDATE ON public.claims
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.claim_version_as_of(p_claim_id uuid, p_at timestamptz)
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
    SELECT v.id
    FROM public.claim_versions v
    WHERE v.claim_id = p_claim_id
      AND v.valid_from <= p_at
      AND (v.valid_until IS NULL OR v.valid_until > p_at)
    ORDER BY v.version_number DESC
    LIMIT 1;
$$;

COMMENT ON FUNCTION public.claim_version_as_of(uuid, timestamptz) IS
    'Time Machine: claim_version id that was in force at timestamp p_at.';
