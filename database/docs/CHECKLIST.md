# Database verification checklist

Use this after migrations (local Docker or a **dev** Supabase project).

- [ ] Extensions `vector`, `pgcrypto`, `pg_trgm` exist
- [ ] 32 public tables listed in `schema/README.md` exist
- [ ] `documents` unique `(org_id, content_sha256)` rejects a second insert
- [ ] `claim_lifecycle_transitions` has 12 legal edges
- [ ] Updating a claim `draft → superseded` raises
- [ ] `claim_version_as_of` returns the 2024 PTO version for mid-2024
- [ ] Seeded `evidence_spans.integrity_ok` is true
- [ ] Reverse contradiction pair is rejected
- [ ] `blast_radius` from PTO-002 includes HYB-001
- [ ] `embeddings` HNSW index exists; `<=>` returns a neighbor
- [ ] Non-superuser Alice sees 0 Cedar claims
- [ ] Viewer cannot insert claims
- [ ] No service-role key is stored in the repo

Automated coverage: `database/tests/run_tests.ps1`.
