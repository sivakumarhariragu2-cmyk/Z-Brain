-- Z-Brain 017: contradiction type, confidence, NLI score (additive)

-- Z-Brain 017: contradiction type, confidence, NLI score (additive)

DO $$
DECLARE
    v_labels text[];
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_type t
        JOIN pg_namespace n ON n.oid = t.typnamespace
        WHERE n.nspname = 'public'
          AND t.typname = 'contradiction_type'
    ) THEN
        CREATE TYPE public.contradiction_type AS ENUM (
            'numerical',
            'temporal',
            'authority',
            'process'
        );
    ELSE
        SELECT array_agg(e.enumlabel ORDER BY e.enumsortorder)
          INTO v_labels
          FROM pg_type t
          JOIN pg_namespace n ON n.oid = t.typnamespace
          JOIN pg_enum e ON e.enumtypid = t.oid
         WHERE n.nspname = 'public'
           AND t.typname = 'contradiction_type';

        IF v_labels IS DISTINCT FROM ARRAY['numerical', 'temporal', 'authority', 'process']::text[] THEN
            RAISE EXCEPTION
                'Incompatible existing public.contradiction_type enum labels: %. Expected exactly: [numerical, temporal, authority, process]',
                v_labels;
        END IF;
    END IF;
END
$$;

ALTER TABLE public.contradictions
    ADD COLUMN IF NOT EXISTS contradiction_type public.contradiction_type;

ALTER TABLE public.contradictions
    ADD COLUMN IF NOT EXISTS confidence numeric(4,3)
        CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1));

ALTER TABLE public.contradictions
    ADD COLUMN IF NOT EXISTS nli_score numeric(8,6)
        CHECK (nli_score IS NULL OR (nli_score >= -1 AND nli_score <= 1));

CREATE INDEX IF NOT EXISTS contradictions_type_idx
    ON public.contradictions (org_id, contradiction_type)
    WHERE contradiction_type IS NOT NULL;

COMMENT ON COLUMN public.contradictions.contradiction_type IS 'Detector class: numerical, temporal, authority, process';
COMMENT ON COLUMN public.contradictions.confidence IS 'Model/rule confidence in [0,1]';
COMMENT ON COLUMN public.contradictions.nli_score IS 'NLI contradiction signal = P(contradiction) - P(entailment) in [-1,1]; 0 means equal contradiction and entailment probabilities; NULL if not scored';
