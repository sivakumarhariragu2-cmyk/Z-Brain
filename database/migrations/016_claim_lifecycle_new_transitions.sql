-- Z-Brain 016: additional legal lifecycle edges
-- Does not delete or replace the original 12 transitions from 006.

INSERT INTO public.claim_lifecycle_transitions (from_status, to_status) VALUES
    ('proposed', 'under_review'),
    ('under_review', 'proposed'),
    ('under_review', 'active'),
    ('under_review', 'verified'),
    ('under_review', 'retired'),
    ('under_review', 'disputed'),
    ('active', 'under_review'),
    ('active', 'verified'),
    ('active', 'expired'),
    ('verified', 'active'),
    ('verified', 'under_review'),
    ('verified', 'disputed'),
    ('verified', 'superseded'),
    ('verified', 'retired'),
    ('verified', 'expired'),
    ('expired', 'retired'),
    ('expired', 'under_review'),
    ('disputed', 'under_review')
ON CONFLICT DO NOTHING;
