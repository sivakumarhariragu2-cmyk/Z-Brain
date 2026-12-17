# Relationships and constraints

## Primary keys

Every operational table uses `uuid` primary keys (`gen_random_uuid()`).

## Important unique keys

| Table | Unique |
|-------|--------|
| `organizations` | `slug` |
| `organization_members` | `(org_id, user_id)` |
| `documents` | `(org_id, content_sha256)` |
| `document_versions` | `(document_id, version_number)`, `(document_id, content_sha256)` |
| `document_chunks` | `(document_version_id, chunk_index)` |
| `claims` | `(org_id, claim_key)` |
| `claim_versions` | `(claim_id, version_number)` |
| `contradictions` | `(org_id, LEAST(a,b), GREATEST(a,b))` |
| `claim_dependencies` | `(org_id, from_claim_id, to_claim_id, dependency_type)` |
| `embeddings` | `(owner_type, owner_id, model_name)` |
| `answer_citations` | `(answer_id, claim_version_id)` |

## Check constraints (selected)

- `claim_key ~ '^[A-Z]{2,8}-[0-9]{3,}$'`
- `content_sha256` / `excerpt_sha256` are 64 hex chars
- `confidence` and answer `confidence` in `[0, 1]`
- `valid_until > valid_from` on versions
- `char_end > char_start` on evidence
- Contradiction endpoints must differ; dependency endpoints must differ
- Feedback row must include rating, helpful flag, correction, or comment

## Foreign keys

- Tenant columns → `organizations(id)` **ON DELETE CASCADE**
- Version rows → parent document/claim **CASCADE**
- `documents.current_version_id` and `claims.current_version_id` are **DEFERRABLE** FKs so a document and its first version can be inserted in one transaction
- Evidence → document version **RESTRICT** so cited bytes are not deleted by accident
- Answer citations → claim versions **RESTRICT**

## Indexes

B-tree on every `(org_id, status)` and parent id. GIN trigram on chunk text and claim statements. HNSW cosine on `embeddings.embedding`.
