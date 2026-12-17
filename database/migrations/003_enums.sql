-- Z-Brain 003: shared enumerations

DO $$ BEGIN
    CREATE TYPE public.member_role AS ENUM ('owner', 'admin', 'editor', 'reviewer', 'viewer');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.document_source_type AS ENUM (
        'upload', 'url', 'email', 'wiki', 'policy', 'minutes', 'contract', 'other'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.document_status AS ENUM (
        'pending', 'processing', 'ready', 'failed', 'archived'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.ingestion_status AS ENUM (
        'queued', 'running', 'succeeded', 'failed', 'cancelled'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.claim_lifecycle_status AS ENUM (
        'draft', 'proposed', 'active', 'disputed', 'superseded', 'retired'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.claim_kind AS ENUM (
        'fact', 'policy', 'decision', 'metric', 'assumption', 'obligation'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.contradiction_severity AS ENUM ('low', 'medium', 'high', 'critical');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.contradiction_status AS ENUM (
        'open', 'reviewing', 'confirmed', 'dismissed', 'resolved'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.review_decision AS ENUM (
        'confirm', 'dismiss', 'needs_more_evidence', 'defer'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.dependency_type AS ENUM (
        'depends_on', 'derived_from', 'impacts', 'constrains', 'implements'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.decision_status AS ENUM (
        'proposed', 'approved', 'rejected', 'reversed', 'expired'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.simulation_status AS ENUM (
        'draft', 'running', 'completed', 'failed', 'archived'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.simulation_action AS ENUM (
        'add_claim', 'modify_claim', 'retire_claim', 'add_dependency', 'remove_dependency'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.debt_type AS ENUM (
        'stale_claim',
        'missing_evidence',
        'unresolved_contradiction',
        'undocumented_decision',
        'expired_policy',
        'coverage_gap'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.work_item_status AS ENUM (
        'open', 'in_progress', 'blocked', 'resolved', 'wont_fix'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.interview_status AS ENUM (
        'draft', 'scheduled', 'in_progress', 'completed', 'cancelled'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.embedding_owner_type AS ENUM (
        'chunk', 'claim_version', 'interview_response', 'document_version'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE public.feedback_target_type AS ENUM (
        'answer', 'claim', 'contradiction', 'citation', 'interview'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
