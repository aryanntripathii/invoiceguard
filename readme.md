# InvoiceGuard

AI accounts-payable agent: upload → LLM extracts → **code validates** → humans approve → CSV export.

Reusable `app/core` platform + `app/invoices` domain. The LLM extracts fields; code alone validates math, GSTIN, dates, duplicates, and status.

## Quick start

Requires **Python 3.12**.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # GEMINI_API_KEY for live extraction; LLM_PROVIDER=fake offline
alembic upgrade head          # or tables auto-create on boot in dev
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 → **Try sandbox** → **Load sample invoices** → review in the drawer → approve → export CSV.

UI is a CSP-strict ES-module app (no build step): warm ledger paper, Literata + DM Sans + JetBrains Mono, light/dark themes. Styleguide at `/static/styleguide.html`.

```bash
# Offline seed with FakeLLM + ground truth (incl. 3 broken invoices)
python scripts/seed_demo.py
# Create a real tenant key
python scripts/create_tenant.py --name "Acme Books"
```

## What the strong backend guarantees

| Principle | How |
|---|---|
| LLM extracts, code decides | State machine + validation pure functions |
| Tenant isolation | API keys → every query scoped; cross-tenant = 404 |
| Exact money | `Decimal` / `NUMERIC(14,2)` |
| Auditable | Append-only `audit_events` on every transition |
| Idempotent upload | SHA-256 per tenant; same bytes → no second LLM call |
| Untrusted files | Magic-byte sniff, size limits, encrypted PDF reject |
| Async processing | `202` + job runner; UI polls |

## API (v1)

Auth: `Authorization: Bearer ig_live_…` or `ig_demo_…`

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness + DB |
| POST | `/v1/demo/sessions` | sandbox tenant + key |
| POST | `/v1/demo/samples` | ingest 4 eval samples (demo tenants only) |
| GET | `/v1/me` | tenant usage + `expires_at` |
| POST | `/v1/invoices` | upload → 202 |
| GET | `/v1/invoices` | list (`status`, `q`, `sort`, `order`, limit, offset) |
| GET | `/v1/invoices/stats` | counts + `approved_total` by currency |
| GET | `/v1/invoices/export.csv` | CSV (formula-safe) |
| GET | `/v1/invoices/{id}/file?inline=1` | preview (PDF/PNG/JPEG/WEBP) |
| POST | `/v1/invoices/{id}/approve` | note required if needs_review |
| POST | `/v1/invoices/{id}/reject` | reason required |
| POST | `/v1/invoices/{id}/retry` | failed → queued |
| DELETE | `/v1/invoices/{id}` | purge file, keep audit row |
| POST | `/v1/leads` | public lead capture (honeypot + consent) |
| POST | `/v1/events` | allow-listed product analytics (auth) |
| GET | `/v1/admin/metrics` | 30-day funnel (`ADMIN_TOKEN`) |
| GET | `/v1/admin/leads.csv` | leads export (`ADMIN_TOKEN`) |

## Eval & tests

```bash
pytest tests/ -q
python eval/eval.py --mode validation
python eval/eval.py --mode extraction   # needs GEMINI_API_KEY + gemini-3.5-flash
```

### Extraction accuracy (fill after a real Gemini run)

Run `python eval/eval.py --mode extraction` with `GEMINI_API_KEY` set, then paste the printed table here:

| Field | Accuracy |
|---|---|
| vendor_name | *pending real extraction eval* |
| invoice_number | *pending real extraction eval* |
| invoice_date | *pending real extraction eval* |
| gstin_or_vat | *pending real extraction eval* |
| currency | *pending real extraction eval* |
| subtotal | *pending real extraction eval* |
| tax_amount | *pending real extraction eval* |
| total | *pending real extraction eval* |
| **OVERALL** | ***pending real extraction eval*** |

## Layout

```
app/core/       # reusable platform (config, db, security, jobs, llm, …)
app/tenants/    # tenants + API keys
app/invoices/   # domain only
app/demo/       # sandbox sessions
app/static/     # ES-module UI (css/, js/views/, js/ui/)
alembic/        # migrations
eval/           # samples + ground truth
tests/          # unit · smoke · edge · security · regression
```

## Production (Phase 3)

1. **Postgres:** set `DATABASE_URL` to the Supabase pooler URL (`postgresql+psycopg://…`).
2. **RLS:** `alembic upgrade head` then `psql $DATABASE_URL -f supabase/rls.sql` (deny-by-default; service role only).
3. **Storage:** create private bucket `invoices`, set `STORAGE_BACKEND=supabase` + service role key.
4. **LLM fallback:** `LLM_FALLBACK_PROVIDER=gemini` (second model) or `openai` (images).
5. **Retention:** schedule a daily `POST /internal/cron/purge` with header `X-Cron-Secret` (e.g. free [cron-job.org](https://cron-job.org)). Do not use a Render cron on the free plan.
6. **CI:** `.github/workflows/ci.yml` runs alembic, pytest, and validation eval on every PR.

## Deploy

`render.yaml` deploys the web service (`alembic upgrade head && uvicorn …`). Set `GEMINI_API_KEY` and `DATABASE_URL` in the Render dashboard; `CRON_SECRET`, `ADMIN_TOKEN`, and `LEADS_HASH_SALT` are auto-generated.

Local disk storage (`STORAGE_BACKEND=local`, `/tmp/storage`) is fine for 24h sandboxes — files vanish on restart. Switch to Supabase storage when you need durable uploads.

## License

[MIT](LICENSE). Never feed real client invoices without a processing agreement.
