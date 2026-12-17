-- Z-Brain 015: add lifecycle enum values only
-- Must commit before 016 uses the new labels (PostgreSQL rule for ALTER TYPE ADD VALUE).
-- Existing enum labels and rows are unchanged.

ALTER TYPE public.claim_lifecycle_status ADD VALUE IF NOT EXISTS 'under_review';
ALTER TYPE public.claim_lifecycle_status ADD VALUE IF NOT EXISTS 'verified';
ALTER TYPE public.claim_lifecycle_status ADD VALUE IF NOT EXISTS 'expired';
