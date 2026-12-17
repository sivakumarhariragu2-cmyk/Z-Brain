-- Z-Brain 007: evidence spans + pgvector embeddings (capabilities 1, 10)

CREATE TABLE IF NOT EXISTS public.evidence_spans (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    claim_version_id        uuid NOT NULL REFERENCES public.claim_versions (id) ON DELETE CASCADE,
    document_version_id     uuid NOT NULL REFERENCES public.document_versions (id) ON DELETE RESTRICT,
    chunk_id                uuid REFERENCES public.document_chunks (id) ON DELETE SET NULL,
    char_start              integer NOT NULL CHECK (char_start >= 0),
    char_end                integer NOT NULL CHECK (char_end > 0),
    excerpt                 text NOT NULL CHECK (length(btrim(excerpt)) > 0),
    excerpt_sha256          text NOT NULL CHECK (excerpt_sha256 ~ '^[a-f0-9]{64}$'),
    locator                 text,
    integrity_ok            boolean NOT NULL DEFAULT true,
    created_at              timestamptz NOT NULL DEFAULT now(),
    CHECK (char_end > char_start)
);

CREATE INDEX IF NOT EXISTS evidence_spans_org_claim_idx
    ON public.evidence_spans (org_id, claim_version_id);
CREATE INDEX IF NOT EXISTS evidence_spans_document_idx
    ON public.evidence_spans (document_version_id);

CREATE OR REPLACE FUNCTION public.sha256_hex(p_text text)
RETURNS text
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT encode(digest(convert_to(p_text, 'UTF8'), 'sha256'), 'hex');
$$;

CREATE OR REPLACE FUNCTION public.stamp_evidence_integrity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_text text;
    v_slice text;
BEGIN
    NEW.excerpt_sha256 := public.sha256_hex(NEW.excerpt);

    SELECT dv.extracted_text
      INTO v_text
      FROM public.document_versions dv
     WHERE dv.id = NEW.document_version_id
       AND dv.org_id = NEW.org_id;

    IF v_text IS NULL THEN
        NEW.integrity_ok := false;
        RETURN NEW;
    END IF;

    IF NEW.char_end > length(v_text) THEN
        NEW.integrity_ok := false;
        RETURN NEW;
    END IF;

    v_slice := substr(v_text, NEW.char_start + 1, NEW.char_end - NEW.char_start);
    NEW.integrity_ok := (v_slice = NEW.excerpt);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_evidence_integrity ON public.evidence_spans;
CREATE TRIGGER trg_evidence_integrity
    BEFORE INSERT OR UPDATE OF excerpt, char_start, char_end, document_version_id
    ON public.evidence_spans
    FOR EACH ROW EXECUTE FUNCTION public.stamp_evidence_integrity();

-- 1536 dimensions matches OpenAI text-embedding-3-small. Change only with a new migration.
CREATE TABLE IF NOT EXISTS public.embeddings (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          uuid NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    owner_type      public.embedding_owner_type NOT NULL,
    owner_id        uuid NOT NULL,
    model_name      text NOT NULL DEFAULT 'text-embedding-3-small',
    embedding       vector(1536) NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_type, owner_id, model_name)
);

CREATE INDEX IF NOT EXISTS embeddings_org_owner_idx
    ON public.embeddings (org_id, owner_type, owner_id);

CREATE INDEX IF NOT EXISTS embeddings_hnsw_cosine_idx
    ON public.embeddings
    USING hnsw (embedding vector_cosine_ops);

COMMENT ON TABLE public.evidence_spans IS
    'Character-offset citation from a claim version into a document version, with SHA-256 integrity.';
COMMENT ON TABLE public.embeddings IS
    'Vector index for chunks, claim versions, and interview answers. Isolated by org_id.';
