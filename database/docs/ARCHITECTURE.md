# Z-Brain database architecture

## Concept

Company knowledge is treated like a versioned codebase:

- **Documents** are sources (commits of evidence).
- **Claims** are structured, testable statements extracted from those sources.
- **Versions + validity windows** are the Time Machine.
- **Dependencies** are the call graph (blast radius).
- **Contradictions** are failing tests on the knowledge graph.
- **Decisions and simulations** record why the graph changed and what a proposed change would break.
- **Debt and interviews** are the backlog of missing or stale knowledge.

Every knowledge row has `org_id` and is isolated with Row Level Security.

## Design rules

1. Identity tables (`claims`, `documents`) stay stable. Wording and bytes live in version tables.
2. Dedup is **per organization** on SHA-256, not global.
3. Evidence stores character offsets plus a SHA-256 of the excerpt. A trigger sets `integrity_ok`.
4. Lifecycle changes are data-driven (`claim_lifecycle_transitions`) so students can read legal edges without hunting through code.
5. Embeddings are `vector(1536)` (OpenAI `text-embedding-3-small`). A later migration can add another column or table if the model changes.
6. `is_sample_data` marks seed rows. Production ingestions must leave it false.

## Module map

```
auth.users 1──1 profiles
                 │
organizations 1──* organization_members *──1 profiles

organizations 1──* documents 1──* document_versions 1──* document_chunks
                      │                  │
                      └──* ingestion_jobs └──* evidence_spans *──1 claim_versions

organizations 1──* claims 1──* claim_versions
                   │              │
                   ├──* claim_lifecycle_events
                   ├──* claim_topics *──1 topics
                   └──* claim_dependencies (from_claim → to_claim)

claim_versions *──* contradictions (canonical unordered pair)
contradictions 1──* contradiction_reviews

organizations 1──* decisions 1──* decision_links (claim|document|contradiction|simulation)
organizations 1──* simulations 1──* simulation_changes
                                 └──* simulation_impacts

organizations 1──* knowledge_queries 1──* knowledge_answers 1──* answer_citations
organizations 1──* feedback_events
organizations 1──* knowledge_gaps 1──* knowledge_debt_items
                                └──* gap_interviews 1──* interview_questions 1──* interview_responses

embeddings(owner_type, owner_id) → chunk | claim_version | interview_response | document_version
```

## Helper functions

| Function | Use |
|----------|-----|
| `current_user_id()` | `auth.uid()`, or local `app.current_user_id` GUC |
| `is_org_member(org_id)` | SECURITY DEFINER membership check |
| `has_org_role(org_id, roles...)` | Write-policy helper |
| `claim_version_as_of(claim_id, ts)` | Time Machine |
| `blast_radius(claim_id, depth)` | Downstream impact walk |
| `sha256_hex(text)` | Evidence and document hashes |

## What backend will do later (out of scope)

- Call an embedding API and `INSERT` into `embeddings`
- Copy files into Supabase Storage and set `document_versions.storage_path`
- Run contradiction detectors and insert `contradictions`
- Serve answers by selecting claim versions as-of a timestamp and joining open contradictions
