# Hosted review of 001–012 and additive 013–019

Status: **drafted, not executed**. No connection to hosted Supabase. Files 001–012 were not edited.

## 001–012 hosted compatibility (do not rewrite those files)

| File | Hosted risk | Safe apply rule |
|------|-------------|-----------------|
| 001 | `CREATE EXTENSION IF NOT EXISTS` | OK on Supabase if `vector` is allowed |
| 002 | Creates `auth` schema, `auth.users`, `auth.uid()`, and roles if missing | **Do not run on hosted Supabase.** Auth is platform-managed. |
| 003 | Enums with duplicate_object guard | OK |
| 004 | `DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users` then recreate | **Skip that trigger block on hosted.** Tables/functions in 004 are OK. |
| 005–011 | `CREATE TABLE IF NOT EXISTS`, indexes, functions | Additive; FK `ON DELETE CASCADE` only affects later app deletes |
| 012 | `GRANT`/`REVOKE` on **ALL TABLES IN SCHEMA public** | **Do not run those ALL TABLES grant/revoke lines on hosted.** Run the per-table RLS loop (lines 18–194), then apply [../schema/hosted_explicit_grants.sql](../schema/hosted_explicit_grants.sql). |

JWT/RLS (design, not live-verified): hosted `auth.uid()` reads the JWT `sub`. `public.current_user_id()` wraps it. `is_org_member` / `has_org_role` are `SECURITY DEFINER` with `search_path = public`. Tenant policies use `org_id`. `FORCE RLS` applies to listed tenant tables.

## Additive order (013–019)

Apply only after 001–012 (with the hosted skips above), each file as its own transaction. **015 must commit before 016.**

1. `013_hosted_compat_guard.sql` — no Auth object creation; create `on_auth_user_created` only if that name is absent
2. `014_claim_version_structured_fields.sql` — nullable structured columns + indexes + `owner_id` FK
3. `015_claim_lifecycle_enum_values.sql` — `under_review`, `verified`, `expired`
4. `016_claim_lifecycle_new_transitions.sql` — extra edges, `ON CONFLICT DO NOTHING`
5. `017_contradiction_metadata.sql` — exact `contradiction_type` enum (`numerical`, `temporal`, `authority`, `process`) with compatibility check + confidence + nli_score
6. `018_knowledge_debt_snapshots.sql` — new table, org RLS, grants on this table only
7. `019_audit_logs.sql` — append-only table (`ON DELETE RESTRICT` on `org_id`), no update/delete policies, mutation trigger, grants on this table only

## Scoring & Normalization Conventions

- **NLI Score (`contradictions.nli_score`):** `numeric(8,6)` in `[-1, 1]` (or `NULL` if not scored), defined as `P(contradiction) - P(entailment)`. `+1.0` = pure contradiction, `> 0` = contradiction-leaning, `0.0` = equal contradiction and entailment probabilities (including pure neutral), `< 0` = entailment-leaning, `-1.0` = pure entailment.
- **Structured `value` (`claim_versions.value`):** Stored as `TEXT` (`1..1000` trimmed chars, nullable) paired with `unit` (`1..64` chars) to support numbers, ranges (`7-14`), booleans, and policy terms without floating-point rounding. Backend normalization parses numeric values into `Decimal` for numerical comparisons.

## Risks

- If 002/004-trigger/012-ALL-TABLES already ran on a project that has other `public` tables, 013–019 cannot undo that. Inspect first after approval.
- 013 still *creates* a trigger if none exists; it never drops/replaces one.
- Enum `ADD VALUE` cannot be used in the same transaction as 016.
- Gemini embeddings: `vector(1536)` matches Option A only if the backend later sets `output_dimensionality=1536` (API default is 3072). Live dimension probe: **NOT RUN**.

## Verification plan (after you approve live apply)

Read-only checks (001–019 & hosted compatibility):
- Extensions: `vector`, `pgcrypto`, `pg_trgm` exist in `pg_extension`.
- 34 public tables exist in `information_schema.tables` and all 34 have `relrowsecurity = true` and `relforcerowsecurity = true` in `pg_class`.
- Effective privileges via `has_table_privilege` (not just `information_schema.role_table_grants`): confirm `anon` and `PUBLIC` have `false` for `SELECT`, `INSERT`, `UPDATE`, `DELETE` on all 34 tables; confirm `authenticated` has `SELECT`-only on `claim_lifecycle_transitions` and `SELECT`/`INSERT`-only on `audit_logs`.
- `013`: `on_auth_user_created` exists on `auth.users` pointing to `public.handle_new_user()`.
- `014`: `claim_versions` has `subject`, `predicate`, `value` (`text`), `unit`, `condition_scope`, `effective_date` (`date`), `owner_id` (`uuid`).
- `015` & `016`: `claim_lifecycle_status` has 9 labels; `claim_lifecycle_transitions` has 30 rows (`12 + 18`).
- `017`: `contradiction_type` has exactly `('numerical', 'temporal', 'authority', 'process')`; `contradictions` has `contradiction_type`, `confidence`, `nli_score`.
- `018` & `019`: `knowledge_debt_snapshots` exists; `audit_logs.org_id` FK has `confdeltype = 'r'` (`RESTRICT`) and both mutation-blocking triggers exist.
- `embeddings.embedding` is `vector(1536)` with `embeddings_hnsw_cosine_idx`.

Write tests must not DELETE production rows, TRUNCATE, or DROP SCHEMA. Seed and `run_tests.ps1` stay unused on hosted.

## Execution results

| Item | Result |
|------|--------|
| Review 001–012 | PASS (static review) |
| Draft 013–019 | PASS (files in `database/migrations/`) |
| Connect to Supabase | NOT RUN |
| Apply 001–019 | NOT RUN |
| JWT/RLS live check | NOT RUN |
| Gemini 1536 live embed | NOT RUN |
| SQL tests | NOT RUN |
| Seed / Docker reset runner | NOT RUN (destructive; skipped) |
