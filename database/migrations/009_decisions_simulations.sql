-- Z-Brain 009: decision lineage + policy simulation lab (capabilities 7, 8)

CREATE TABLE IF NOT EXISTS public.decisions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    title           text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 300),
    rationale       text,
    decision_type   text NOT NULL DEFAULT 'policy'
                    CHECK (decision_type IN ('policy', 'operational', 'exception', 'investment')),
    status          public.decision_status NOT NULL DEFAULT 'proposed',
    decided_at      timestamptz,
    decided_by      uuid REFERENCES public.profiles (id),
    created_by      uuid REFERENCES public.profiles (id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.decision_links (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    decision_id     uuid NOT NULL REFERENCES public.decisions (id) ON DELETE CASCADE,
    entity_type     text NOT NULL CHECK (entity_type IN ('claim', 'document', 'contradiction', 'simulation')),
    entity_id       uuid NOT NULL,
    relation        text NOT NULL CHECK (relation IN (
                        'based_on', 'implements', 'supersedes', 'conflicts_with', 'simulated_by'
                    )),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (decision_id, entity_type, entity_id, relation)
);

CREATE INDEX IF NOT EXISTS decisions_org_status_idx ON public.decisions (org_id, status);
CREATE INDEX IF NOT EXISTS decision_links_entity_idx ON public.decision_links (entity_type, entity_id);

DROP TRIGGER IF EXISTS trg_decisions_updated_at ON public.decisions;
CREATE TRIGGER trg_decisions_updated_at
    BEFORE UPDATE ON public.decisions
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE IF NOT EXISTS public.simulations (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    name            text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
    description     text,
    status          public.simulation_status NOT NULL DEFAULT 'draft',
    baseline_as_of  timestamptz NOT NULL DEFAULT now(),
    created_by      uuid REFERENCES public.profiles (id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    completed_at    timestamptz
);

CREATE TABLE IF NOT EXISTS public.simulation_changes (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    simulation_id   uuid NOT NULL REFERENCES public.simulations (id) ON DELETE CASCADE,
    action          public.simulation_action NOT NULL,
    claim_id        uuid REFERENCES public.claims (id) ON DELETE SET NULL,
    payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
    sort_order      integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.simulation_impacts (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    simulation_id           uuid NOT NULL REFERENCES public.simulations (id) ON DELETE CASCADE,
    affected_claim_id       uuid REFERENCES public.claims (id) ON DELETE SET NULL,
    affected_decision_id    uuid REFERENCES public.decisions (id) ON DELETE SET NULL,
    impact_severity         public.contradiction_severity NOT NULL DEFAULT 'medium',
    explanation             text NOT NULL,
    created_at              timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS simulation_changes_sim_idx ON public.simulation_changes (simulation_id, sort_order);
CREATE INDEX IF NOT EXISTS simulation_impacts_sim_idx ON public.simulation_impacts (simulation_id);
