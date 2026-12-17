-- Z-Brain 005: documents, versions, chunks, ingestion (capability 1 + time machine)

CREATE TABLE IF NOT EXISTS public.documents (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    title               text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 500),
    source_type         public.document_source_type NOT NULL DEFAULT 'upload',
    source_uri          text,
    content_sha256      text NOT NULL CHECK (content_sha256 ~ '^[a-f0-9]{64}$'),
    status              public.document_status NOT NULL DEFAULT 'pending',
    current_version_id  uuid,
    is_sample_data      boolean NOT NULL DEFAULT false,
    ingested_at         timestamptz,
    created_by          uuid REFERENCES public.profiles (id),
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (org_id, content_sha256)
);

COMMENT ON TABLE public.documents IS
    'Logical document identity. Deduplicated per organization by SHA-256 of canonical bytes.';
COMMENT ON COLUMN public.documents.is_sample_data IS
    'True only for seed/test documents. Production ingestions must keep this false.';

CREATE TABLE IF NOT EXISTS public.document_versions (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    document_id         uuid NOT NULL REFERENCES public.documents (id) ON DELETE CASCADE,
    version_number      integer NOT NULL CHECK (version_number >= 1),
    content_sha256      text NOT NULL CHECK (content_sha256 ~ '^[a-f0-9]{64}$'),
    mime_type           text,
    byte_size           integer CHECK (byte_size IS NULL OR byte_size >= 0),
    storage_path        text,
    extracted_text      text,
    valid_from          timestamptz NOT NULL DEFAULT now(),
    valid_until         timestamptz,
    created_by          uuid REFERENCES public.profiles (id),
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, version_number),
    UNIQUE (document_id, content_sha256),
    CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE TABLE IF NOT EXISTS public.document_chunks (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    document_version_id     uuid NOT NULL REFERENCES public.document_versions (id) ON DELETE CASCADE,
    chunk_index             integer NOT NULL CHECK (chunk_index >= 0),
    content                 text NOT NULL CHECK (length(btrim(content)) > 0),
    token_count             integer CHECK (token_count IS NULL OR token_count >= 0),
    char_start              integer CHECK (char_start IS NULL OR char_start >= 0),
    char_end                integer CHECK (char_end IS NULL OR char_end >= 0),
    page_number             integer CHECK (page_number IS NULL OR page_number >= 1),
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_version_id, chunk_index),
    CHECK (char_end IS NULL OR char_start IS NULL OR char_end >= char_start)
);

CREATE TABLE IF NOT EXISTS public.ingestion_jobs (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    document_id     uuid REFERENCES public.documents (id) ON DELETE SET NULL,
    status          public.ingestion_status NOT NULL DEFAULT 'queued',
    error_message   text,
    started_at      timestamptz,
    finished_at     timestamptz,
    created_by      uuid REFERENCES public.profiles (id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS documents_current_version_fk;
ALTER TABLE public.documents
    ADD CONSTRAINT documents_current_version_fk
    FOREIGN KEY (current_version_id)
    REFERENCES public.document_versions (id)
    ON DELETE SET NULL
    DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX IF NOT EXISTS documents_org_idx ON public.documents (org_id);
CREATE INDEX IF NOT EXISTS documents_org_status_idx ON public.documents (org_id, status);
CREATE INDEX IF NOT EXISTS document_versions_org_doc_idx ON public.document_versions (org_id, document_id);
CREATE INDEX IF NOT EXISTS document_versions_valid_idx
    ON public.document_versions (document_id, valid_from, valid_until);
CREATE INDEX IF NOT EXISTS document_chunks_org_version_idx
    ON public.document_chunks (org_id, document_version_id);
CREATE INDEX IF NOT EXISTS document_chunks_trgm_idx
    ON public.document_chunks USING gin (content gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ingestion_jobs_org_status_idx
    ON public.ingestion_jobs (org_id, status);

DROP TRIGGER IF EXISTS trg_documents_updated_at ON public.documents;
CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
