-- Z-Brain 010: dispute-aware answers + human feedback (capabilities 5, 11)

CREATE TABLE IF NOT EXISTS public.knowledge_queries (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    question_text       text NOT NULL CHECK (length(btrim(question_text)) BETWEEN 1 AND 4000),
    as_of               timestamptz NOT NULL DEFAULT now(),
    asked_by            uuid REFERENCES public.profiles (id),
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.knowledge_answers (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    query_id            uuid NOT NULL REFERENCES public.knowledge_queries (id) ON DELETE CASCADE,
    answer_text         text NOT NULL,
    confidence          numeric(4,3) NOT NULL DEFAULT 0.500
                        CHECK (confidence >= 0 AND confidence <= 1),
    has_disputes        boolean NOT NULL DEFAULT false,
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.answer_citations (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    answer_id           uuid NOT NULL REFERENCES public.knowledge_answers (id) ON DELETE CASCADE,
    claim_version_id    uuid NOT NULL REFERENCES public.claim_versions (id) ON DELETE RESTRICT,
    evidence_span_id    uuid REFERENCES public.evidence_spans (id) ON DELETE SET NULL,
    is_disputed         boolean NOT NULL DEFAULT false,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (answer_id, claim_version_id)
);

CREATE OR REPLACE FUNCTION public.flag_answer_disputes()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.is_disputed := EXISTS (
        SELECT 1
        FROM public.claim_versions cv
        JOIN public.claims c ON c.id = cv.claim_id
        WHERE cv.id = NEW.claim_version_id
          AND (
              c.lifecycle_status = 'disputed'
              OR EXISTS (
                  SELECT 1
                  FROM public.contradictions x
                  WHERE x.status IN ('open', 'reviewing', 'confirmed')
                    AND (x.claim_version_a_id = cv.id OR x.claim_version_b_id = cv.id)
              )
          )
    );

    UPDATE public.knowledge_answers a
       SET has_disputes = EXISTS (
            SELECT 1 FROM public.answer_citations c
            WHERE c.answer_id = a.id AND c.is_disputed
       ) OR NEW.is_disputed
     WHERE a.id = NEW.answer_id;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_answer_citations_disputes ON public.answer_citations;
CREATE TRIGGER trg_answer_citations_disputes
    BEFORE INSERT OR UPDATE OF claim_version_id
    ON public.answer_citations
    FOR EACH ROW EXECUTE FUNCTION public.flag_answer_disputes();

CREATE TABLE IF NOT EXISTS public.feedback_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    target_type     public.feedback_target_type NOT NULL,
    target_id       uuid NOT NULL,
    rating          smallint CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    is_helpful      boolean,
    correction_text text,
    comment         text,
    created_by      uuid REFERENCES public.profiles (id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (rating IS NOT NULL OR is_helpful IS NOT NULL OR correction_text IS NOT NULL OR comment IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS knowledge_queries_org_idx ON public.knowledge_queries (org_id, created_at DESC);
CREATE INDEX IF NOT EXISTS knowledge_answers_query_idx ON public.knowledge_answers (query_id);
CREATE INDEX IF NOT EXISTS answer_citations_answer_idx ON public.answer_citations (answer_id);
CREATE INDEX IF NOT EXISTS feedback_events_target_idx
    ON public.feedback_events (org_id, target_type, target_id);
