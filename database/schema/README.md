# Schema index

Executable definitions live in `../migrations/`. After `tests/run_tests.ps1` succeeds, `current.sql` is a `pg_dump --schema-only` of the public schema.

## Tables by capability

| Capability | Tables |
|------------|--------|
| Tenancy | `organizations`, `profiles`, `organization_members` |
| 1 Ingestion | `documents`, `document_versions`, `document_chunks`, `ingestion_jobs`, `embeddings` |
| 2 Claim ledger | `claims`, `claim_versions`, `topics`, `claim_topics` |
| 3 Contradictions | `contradictions`, `contradiction_reviews` |
| 4 Blast radius | `claim_dependencies` + function `blast_radius` |
| 5 Dispute-aware answers | `knowledge_queries`, `knowledge_answers`, `answer_citations` |
| 6 Time machine | `valid_from` / `valid_until` on versions + `claim_version_as_of` |
| 7 Decision lineage | `decisions`, `decision_links` |
| 8 Policy simulation | `simulations`, `simulation_changes`, `simulation_impacts` |
| 9 Claim lifecycle | `claim_lifecycle_transitions`, `claim_lifecycle_events` |
| 10 Evidence integrity | `evidence_spans` + SHA-256 trigger |
| 11 Human feedback | `feedback_events` |
| 12 Knowledge debt | `knowledge_debt_items`, `knowledge_gaps` |
| 13 Gap interviews | `gap_interviews`, `interview_questions`, `interview_responses` |

Cardinality notes are in `../docs/ER.md`.
