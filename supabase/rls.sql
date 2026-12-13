-- InvoiceGuard production hardening for Supabase Postgres
-- Run AFTER alembic upgrade head (or after schema.sql).
-- Backend must use the DATABASE_URL with the service role / direct DB password.
-- The anon key must NEVER be used by the API — RLS denies all anon access.

-- ---------------------------------------------------------------------------
-- Row Level Security: deny by default (no policies for anon/authenticated)
-- Service role bypasses RLS; this is the second isolation layer.
-- ---------------------------------------------------------------------------

alter table public.tenants enable row level security;
alter table public.api_keys enable row level security;
alter table public.invoices enable row level security;
alter table public.audit_events enable row level security;

-- Drop any leftover demo "allow all" policies from early prototypes
drop policy if exists "Allow all for demo" on public.invoices;
drop policy if exists "Allow all for demo" on public.tenants;
drop policy if exists "Allow all for demo" on public.api_keys;
drop policy if exists "Allow all for demo" on public.audit_events;

-- Explicit deny for authenticated/anon (defense in depth; no USING true)
-- No CREATE POLICY = no access for non-bypass roles.

-- ---------------------------------------------------------------------------
-- Audit events are append-only
-- ---------------------------------------------------------------------------

create or replace function public.reject_audit_mutation()
returns trigger
language plpgsql
as $$
begin
  raise exception 'audit_events is append-only';
end;
$$;

drop trigger if exists audit_events_no_update on public.audit_events;
drop trigger if exists audit_events_no_delete on public.audit_events;

create trigger audit_events_no_update
  before update on public.audit_events
  for each row execute function public.reject_audit_mutation();

create trigger audit_events_no_delete
  before delete on public.audit_events
  for each row execute function public.reject_audit_mutation();

-- ---------------------------------------------------------------------------
-- Storage bucket (run in Storage settings or via API)
-- ---------------------------------------------------------------------------
-- Bucket name: invoices (private)
-- Path layout: {tenant_id}/{sha256}.{ext}
-- Backend uploads with the service role key; never expose objects publicly.
