-- InvoiceGuard — apply Alembic first, then RLS.
-- Prefer:
--   alembic upgrade head
--   psql $DATABASE_URL -f supabase/rls.sql
--
-- This file documents the production order. Do NOT use the old "allow all" demo policy.

-- 1) Schema: managed by Alembic (alembic/versions/001_initial.py)
-- 2) Hardening: supabase/rls.sql (RLS deny-by-default + audit append-only triggers)
-- 3) Storage: create private bucket "invoices" in Supabase Storage
-- 4) Env on Render:
--      DATABASE_URL=postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
--      STORAGE_BACKEND=supabase
--      SUPABASE_URL=https://<ref>.supabase.co
--      SUPABASE_SERVICE_ROLE_KEY=<service_role>
--      SUPABASE_STORAGE_BUCKET=invoices

select 'Run alembic upgrade head, then supabase/rls.sql' as next_step;
