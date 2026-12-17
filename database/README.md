# Z-Brain database (Phase 1)

PostgreSQL schema for **Continuous Integration for Company Knowledge**.

This folder is the only implementation from Phase 1. There is no frontend and no backend API here.

## Layout

| Path | Purpose |
|------|---------|
| `migrations/` | Numbered, Supabase-compatible SQL. Source of truth. |
| `schema/` | Human index of tables plus `current.sql` (dumped after tests). |
| `seeds/` | **SAMPLE DATA** for a fictional company (Northstar Logistics) and a second tenant. |
| `tests/` | Automated SQL tests plus `run_tests.ps1`. |
| `docs/` | Architecture, ER diagram, RLS, Supabase setup, verification checklist. |
| `.env.example` | Connection template. Copy to `.env`. Never put a service-role key in git. |

## How to run tests locally

1. Install Docker Desktop.
2. From this `database/` folder:

```powershell
copy .env.example .env
# set POSTGRES_PASSWORD in .env to any local-only value
.\tests\run_tests.ps1
```

The script starts `pgvector/pgvector:pg16`, applies migrations, loads SAMPLE seed data, and runs SQL assertions. A test is reported as passed only when PostgreSQL executed it.

## How this maps to the 13 capabilities

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Next phase

Do not start backend or frontend work until this database layer is approved.
