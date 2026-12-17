-- Z-Brain 014: structured fields on claim_versions (additive columns)
-- Existing rows remain valid: all new columns are nullable.

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS subject text
        CHECK (subject IS NULL OR length(btrim(subject)) BETWEEN 1 AND 500);

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS predicate text
        CHECK (predicate IS NULL OR length(btrim(predicate)) BETWEEN 1 AND 200);

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS value text
        CHECK (value IS NULL OR length(btrim(value)) BETWEEN 1 AND 1000);

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS unit text
        CHECK (unit IS NULL OR length(btrim(unit)) BETWEEN 1 AND 64);

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS condition_scope text
        CHECK (condition_scope IS NULL OR length(btrim(condition_scope)) BETWEEN 1 AND 1000);

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS effective_date date;

ALTER TABLE public.claim_versions
    ADD COLUMN IF NOT EXISTS owner_id uuid
        REFERENCES public.profiles (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS claim_versions_structured_idx
    ON public.claim_versions (org_id, subject, predicate)
    WHERE subject IS NOT NULL AND predicate IS NOT NULL;

CREATE INDEX IF NOT EXISTS claim_versions_owner_idx
    ON public.claim_versions (owner_id)
    WHERE owner_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS claim_versions_effective_date_idx
    ON public.claim_versions (org_id, effective_date)
    WHERE effective_date IS NOT NULL;

COMMENT ON COLUMN public.claim_versions.subject IS 'Structured claim subject, e.g. Full-time employees';
COMMENT ON COLUMN public.claim_versions.predicate IS 'Structured relation, e.g. receives_pto_days';
COMMENT ON COLUMN public.claim_versions.value IS 'Typed object as text so numeric and categorical values both fit';
COMMENT ON COLUMN public.claim_versions.unit IS 'Optional unit, e.g. days, percent, INR';
COMMENT ON COLUMN public.claim_versions.condition_scope IS 'When/where the claim applies, e.g. warehouse staff';
COMMENT ON COLUMN public.claim_versions.effective_date IS 'Business-effective date of this version (distinct from valid_from system time)';
COMMENT ON COLUMN public.claim_versions.owner_id IS 'Accountable person for this claim version; not the same as created_by';
