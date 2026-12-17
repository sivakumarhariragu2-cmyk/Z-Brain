-- Z-Brain 008: contradictions, reviews, blast-radius dependencies (capabilities 3, 4)

CREATE TABLE IF NOT EXISTS public.contradictions (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    claim_version_a_id      uuid NOT NULL REFERENCES public.claim_versions (id) ON DELETE CASCADE,
    claim_version_b_id      uuid NOT NULL REFERENCES public.claim_versions (id) ON DELETE CASCADE,
    description             text NOT NULL CHECK (length(btrim(description)) > 0),
    severity                public.contradiction_severity NOT NULL DEFAULT 'medium',
    status                  public.contradiction_status NOT NULL DEFAULT 'open',
    detection_method        text NOT NULL DEFAULT 'manual'
                            CHECK (detection_method IN ('manual', 'embedding', 'rule', 'llm')),
    detected_at             timestamptz NOT NULL DEFAULT now(),
    created_by              uuid REFERENCES public.profiles (id),
    CHECK (claim_version_a_id <> claim_version_b_id)
);

-- Canonical pair order so (A,B) and (B,A) cannot both exist.
CREATE UNIQUE INDEX IF NOT EXISTS contradictions_pair_uidx
    ON public.contradictions (
        org_id,
        LEAST(claim_version_a_id, claim_version_b_id),
        GREATEST(claim_version_a_id, claim_version_b_id)
    );

CREATE INDEX IF NOT EXISTS contradictions_org_status_idx
    ON public.contradictions (org_id, status);

CREATE TABLE IF NOT EXISTS public.contradiction_reviews (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    contradiction_id    uuid NOT NULL REFERENCES public.contradictions (id) ON DELETE CASCADE,
    reviewer_id         uuid NOT NULL REFERENCES public.profiles (id),
    decision            public.review_decision NOT NULL,
    notes               text,
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS contradiction_reviews_contradiction_idx
    ON public.contradiction_reviews (contradiction_id, created_at);

CREATE TABLE IF NOT EXISTS public.claim_dependencies (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    from_claim_id       uuid NOT NULL REFERENCES public.claims (id) ON DELETE CASCADE,
    to_claim_id         uuid NOT NULL REFERENCES public.claims (id) ON DELETE CASCADE,
    dependency_type     public.dependency_type NOT NULL,
    notes               text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    CHECK (from_claim_id <> to_claim_id),
    UNIQUE (org_id, from_claim_id, to_claim_id, dependency_type)
);

CREATE INDEX IF NOT EXISTS claim_dependencies_from_idx
    ON public.claim_dependencies (from_claim_id);
CREATE INDEX IF NOT EXISTS claim_dependencies_to_idx
    ON public.claim_dependencies (to_claim_id);

CREATE OR REPLACE FUNCTION public.blast_radius(p_claim_id uuid, p_max_depth integer DEFAULT 8)
RETURNS TABLE (
    claim_id uuid,
    depth integer,
    via_type public.dependency_type
)
LANGUAGE sql
STABLE
AS $$
    WITH RECURSIVE walk AS (
        SELECT
            d.to_claim_id AS claim_id,
            1 AS depth,
            d.dependency_type AS via_type
        FROM public.claim_dependencies d
        WHERE d.from_claim_id = p_claim_id
        UNION
        SELECT
            d.to_claim_id,
            w.depth + 1,
            d.dependency_type
        FROM walk w
        JOIN public.claim_dependencies d ON d.from_claim_id = w.claim_id
        WHERE w.depth < p_max_depth
    )
    SELECT DISTINCT ON (walk.claim_id) walk.claim_id, walk.depth, walk.via_type
    FROM walk
    ORDER BY walk.claim_id, walk.depth;
$$;

COMMENT ON FUNCTION public.blast_radius(uuid, integer) IS
    'Downstream claims reachable from p_claim_id through claim_dependencies.';
