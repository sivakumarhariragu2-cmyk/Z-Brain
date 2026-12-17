# Row Level Security summary

All tenant tables use `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`.

`service_role` is created with `BYPASSRLS` (Supabase default). That key must never ship to a browser.

## How the current user is resolved

1. Hosted Supabase: `auth.uid()` from the JWT.
2. Local tests: `SET app.current_user_id = '<uuid>'` (see `auth.uid()` stub in `002_auth_compat.sql`).

`is_org_member(org_id)` is `SECURITY DEFINER` so membership can be read without RLS recursion.

## Policies

| Table | SELECT | INSERT | UPDATE | DELETE |
|-------|--------|--------|--------|--------|
| `organizations` | member | any authenticated (bootstrap) | owner, admin | none |
| `profiles` | self or same-org colleague | self | self | none |
| `organization_members` | self or fellow member | owner/admin, or first member of a new org | owner/admin | owner/admin |
| `claim_lifecycle_transitions` | authenticated | none | none | none |
| All other `org_id` tables | member | reviewer+ | editor, admin, owner | admin, owner |

Reviewers can insert `contradiction_reviews` and other rows under the shared insert policy; viewers are read-only.

## Isolation guarantee

A user in Northstar cannot `SELECT` Cedar Health claims, documents, embeddings, or interviews. Tests in `tests/03_vector_txn_rls.sql` execute that check as a non-superuser.
