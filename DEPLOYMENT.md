# Z-Brain Production Deployment Guide

This document describes the production deployment setup for Z-Brain across **GitHub**, **Supabase**, **Render** (FastAPI backend), and **Vercel** (React + Vite frontend).

> **Security rule:** Never commit `.env` files or place backend secrets (`SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_PASSWORD`, `GEMINI_API_KEY`, `GEMINI_BACKUP_API_KEY`) in Vercel or `frontend/.env`.

---

## 1. Repository & GitHub Setup

- `.gitignore` excludes `.env`, `backend/.env`, `frontend/.env`, `database/.env`, `.venv/`, `frontend/node_modules/`, and `frontend/dist/`.
- Before pushing, ensure Git is initialized in `C:\Users\Hariharan\Desktop\Zbrain` (`git init`), verify `git status` shows no `.env` files, commit, and push to your GitHub repository.

---

## 2. Supabase (PostgreSQL + pgvector + Auth + Storage)

1. Confirm migrations `001`–`019` and `hosted_explicit_grants.sql` are applied on your hosted Supabase project.
2. **Pending migration:** Confirm whether `database/migrations/020_organization_invitations.sql` has been applied; apply it in Supabase SQL Editor (or via `psql` with SSL) before using organization invitations in production.
3. In **Supabase Dashboard → Authentication → URL Configuration**, add your production Vercel URL (e.g., `https://your-app.vercel.app`) to **Site URL** and **Redirect URLs** (`https://your-app.vercel.app/**`).

---

## 3. Render (FastAPI Backend)

Deployment is defined in [`render.yaml`](./render.yaml) (`rootDir: backend`).

### Service Settings
- **Runtime:** Python (`3.11.11`)
- **Root Directory:** `backend`
- **Plan:** `standard` (2 GB RAM recommended when `OCR_PROVIDER=local` loads RapidOCR + PyTorch + `microsoft/trocr-small-handwritten`; Render Free 512 MB RAM may OOM during TrOCR inference).
- **Build Command:**
  ```bash
  pip install --upgrade pip && pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
  ```
- **Start Command:**
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port $PORT
  ```
- **Health Check Path:** `/api/v1/health`

### Required Render Environment Variables (Names Only)
- `PYTHON_VERSION` (`3.11.11`)
- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY` *(backend-only)*
- `SUPABASE_DB_HOST`
- `SUPABASE_DB_PORT` (`5432`)
- `SUPABASE_DB_NAME` (`postgres`)
- `SUPABASE_DB_USER`
- `SUPABASE_DB_PASSWORD` *(backend-only)*
- `GEMINI_API_KEY` *(backend-only)*
- `GEMINI_BACKUP_API_KEY` *(backend-only, optional fallback)*
- `GEMINI_MODEL` (`gemini-3.5-flash-lite`)
- `GEMINI_EMBEDDING_MODEL` (`gemini-embedding-001`)
- `EMBEDDING_DIMENSIONS` (`1536`)
- `OCR_PROVIDER` (`local`)
- `TROCR_MODEL_NAME` (`microsoft/trocr-small-handwritten`)
- `CORS_ORIGINS` (comma-separated allowed origins, e.g. `https://your-app.vercel.app`)
- `APP_FRONTEND_URL` (primary frontend URL, e.g. `https://your-app.vercel.app`; automatically included in CORS origins)
- `CORS_ORIGIN_REGEX` *(optional, e.g. `https://.*\.vercel\.app` for Vercel preview deployments)*

> **Note on local OCR cold starts:** `microsoft/trocr-small-handwritten` downloads lazily from Hugging Face Hub on the first handwritten OCR request unless cached.

---

## 4. Vercel (React + Vite Frontend)

### Project Settings
- **Framework Preset:** Vite
- **Root Directory:** `frontend`
- **Build Command:** `npm run build` (`tsc -b && vite build`)
- **Output Directory:** `dist`
- **SPA Routing:** Configured in [`frontend/vercel.json`](./frontend/vercel.json) to rewrite non-asset, non-API routes (`/((?!assets/|api/).*)`) to `/index.html`.

### Required Vercel Environment Variables (Names Only)
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `VITE_API_BASE_URL` (e.g. `https://your-render-service.onrender.com/api/v1`)

> **Never** add `SUPABASE_SERVICE_ROLE_KEY`, database passwords, or Gemini API keys to Vercel.

---

## 5. Post-Deploy Verification Checklist

1. `GET https://YOUR-RENDER-BACKEND/api/v1/health` returns `200 OK` (`{"status": "ok", ...}`).
2. Open `https://YOUR-VERCEL-FRONTEND`, sign in, and refresh on a nested route (e.g. `/documents`, `/claims`) to verify SPA rewrites.
3. Verify browser network requests target `https://YOUR-RENDER-BACKEND/api/v1/...` without CORS errors.
