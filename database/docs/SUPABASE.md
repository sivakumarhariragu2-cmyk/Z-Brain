# Supabase setup (do not deploy from this phase)

Phase 1 only **prepares** migrations. Do not create production data or expose keys.

## 1. Create a project

In the Supabase dashboard, create a project. Enable the **vector** extension if it is not already enabled (migration `001_extensions.sql` also does `CREATE EXTENSION IF NOT EXISTS vector`).

## 2. Copy connection values into `database/.env`

Use `.env.example` as the template:

- `SUPABASE_URL`
- `SUPABASE_ANON_KEY` (safe for later frontend use)
- Database password for `postgres` (dashboard → Project Settings → Database)

Leave `SUPABASE_SERVICE_ROLE_KEY` out of git and out of any client app. If the backend needs it later, store it in a server secret manager.

## 3. Apply migrations

**Option A — SQL editor:** paste `001` through `012` in order.

**Option B — Supabase CLI** (already installed if `supabase --version` works):

```powershell
cd C:\Users\Hariharan\Desktop\Zbrain
supabase login
supabase link --project-ref <your-ref>
# copy files into supabase/migrations with timestamps, then:
# supabase db push
```

The files in `database/migrations/` are valid Postgres and do not call Supabase-only APIs except `auth.uid()` / `auth.users`, which exist on hosted projects. `002_auth_compat.sql` creates those objects **only when they are missing**, so it is safe locally and on Supabase.

## 4. Seed (optional)

`seeds/001_sample_northstar.sql` is labeled SAMPLE DATA. Run it only on a dev project.

## 5. Auth users

On hosted Supabase, insert users through Auth, not by writing `auth.users` by hand. The `handle_new_user` trigger copies each new auth user into `profiles`.

Local Docker tests insert into `auth.users` so the trigger can be exercised without the Auth HTTP API.
