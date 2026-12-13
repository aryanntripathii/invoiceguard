# InvoiceGuard — Architecture

AI accounts-payable agent: upload supplier invoices → an LLM extracts the fields → **deterministic code** validates them → humans approve or reject → export to accounting.

This document is the source of truth for how the backend is built. The UI can change any time; the rules here should not change without a written decision (see [Decision log](#13-decision-log)).

---

## 1. Principles

1. **The LLM extracts, code decides.** The model never sets a status, approves anything or touches money logic. It returns data; validation and the state machine decide.
2. **Every row belongs to a tenant.** No query runs without a `tenant_id`. Isolation is enforced in the data-access layer, and again in Postgres with row-level security (RLS).
3. **Money is exact.** `Decimal` in Python, `NUMERIC(14,2)` in Postgres. Never `float`.
4. **Everything is auditable.** Every state change writes an append-only audit event with who, what, when and the request ID.
5. **Idempotent by default.** The same file uploaded twice is processed once.
6. **Untrusted input everywhere.** Files, extracted text and LLM output are all validated before use.
7. **Swappable vendors.** LLM provider, storage and database sit behind interfaces, so we can change vendors without touching domain code.
8. **Fail fast on config, fail soft on work.** A missing secret stops the app at boot; a failed extraction becomes a `failed` invoice that can be retried, never a crash.

---

## 2. Reusable layout (the template for the next projects)

`app/core` knows nothing about invoices. The next product copies `app/core` unchanged and only writes a new domain module.

```
app/
  main.py                  # app factory: middleware, routers, error handlers, static UI
  core/                    # ── REUSABLE PLATFORM ─────────────────────────────
    config.py              # pydantic-settings, env vars only, fail fast in prod
    logging.py             # JSON logs, request_id on every line
    middleware.py          # request ID, security headers, body size guard
    errors.py              # AppError → {"error": {code, message, request_id}}
    db.py                  # SQLAlchemy engine/session, Base, Money type
    security.py            # API keys (generate, hash, verify) → Principal(tenant, key)
    tenancy.py             # TenantScopedRepository base: every query filtered by tenant
    ratelimit.py           # per-key / per-IP limits
    audit.py               # AuditEvent model + record_event()
    files.py               # magic-byte sniffing, size limits, SHA-256, encrypted-PDF check
    storage.py             # StorageBackend interface: Local now, Supabase Storage/S3 later
    jobs.py                # JobRunner interface: thread pool now, queue later; retries + backoff
    llm/
      base.py              # LLMProvider protocol + LLMResponse(text, model, latency, tokens)
      gemini.py            # Gemini implementation (timeouts, transient-error mapping)
      fake.py              # deterministic provider for tests + offline demo
      factory.py           # picks provider from config
  tenants/                 # tenant + API key models, GET /v1/me
  demo/                    # sandbox workspaces for the public demo
  invoices/                # ── DOMAIN (the only invoice-specific code) ───────
    models.py              # Invoice ORM
    schemas.py             # ExtractedInvoice (Decimal), API in/out models
    state.py               # state machine: allowed transitions
    extraction.py          # prompt, PROMPT_VERSION, parse + schema-validate LLM output
    validation.py          # math, GSTIN, dates, duplicates (pure functions)
    service.py             # ingest → enqueue → process → approve/reject/retry/delete
    router.py              # /v1/invoices endpoints
    export.py              # CSV export with formula-injection protection
  static/                  # UI (index.html, app.css, app.js) — no inline scripts
alembic/                   # migrations (schema changes only through these)
scripts/                   # create_tenant.py, seed_demo.py, purge_expired.py, generate_samples.py
eval/                      # samples, ground truth, eval.py
tests/
```

**Rule:** domain modules can import `core`; `core` never imports a domain module.

---

## 3. Data model

### tenants
| column | type | notes |
|---|---|---|
| id | uuid pk | |
| name | text | |
| is_demo | bool | sandbox workspaces |
| auto_approve_clean | bool | if true, invoices that pass all checks go straight to `approved` (actor = `system`) |
| retention_days | int | default 90 |
| max_invoices | int null | quota (demo = 25) |
| expires_at | timestamptz null | demo tenants expire after 24 h |
| created_at | timestamptz | |

### api_keys
| column | type | notes |
|---|---|---|
| id | uuid pk | |
| tenant_id | fk | |
| name | text | shown as the actor in audit events ("Aryan") |
| prefix | text | first 8 chars, for display and lookup |
| key_hash | text unique | **SHA-256 of the key. The plaintext key is shown once and never stored.** |
| revoked_at | timestamptz null | |
| last_used_at | timestamptz null | |

Key format: `ig_live_<32 random url-safe chars>` (sandbox: `ig_demo_…`).

### invoices
| column | type | notes |
|---|---|---|
| id | uuid pk | |
| tenant_id | fk, indexed | |
| status | text | see state machine |
| filename | text | original name, display only (never used as a path) |
| mime_type | text | from magic bytes, not the extension |
| size_bytes | int | |
| sha256 | char(64) | **unique (tenant_id, sha256)** → idempotency |
| storage_key | text | `{tenant_id}/{sha256}.{ext}` |
| vendor_name, vendor_address, invoice_number | text | |
| invoice_date, due_date | **date** | not text |
| gstin_or_vat | text | |
| currency | char(3) | ISO 4217 |
| subtotal, tax_amount, total | **numeric(14,2)** | |
| line_items | jsonb | amounts stored as strings, parsed to Decimal |
| issues | jsonb | `[{code, message, severity}]` |
| llm_provider, llm_model, prompt_version | text | reproducibility |
| llm_latency_ms, input_tokens, output_tokens | int | cost + performance tracking |
| attempts | int | job retries |
| error_code, error_message | text | for `failed` |
| reviewed_by, review_note, reviewed_at | | human decision |
| exported_at | timestamptz null | |
| deleted_at | timestamptz null | file purged, row kept for the audit trail |
| created_at, updated_at | timestamptz | |

Indexes: `(tenant_id, status, created_at desc)`, `(tenant_id, lower(vendor_name), lower(invoice_number))`.

### audit_events (append-only)
| column | type |
|---|---|
| id | bigserial pk |
| tenant_id | fk |
| actor | text (`api_key:<name>` / `system`) |
| action | text (`invoice.uploaded`, `invoice.extracted`, `invoice.approved`, …) |
| entity_type, entity_id | text |
| data | jsonb (old → new status, reason, issue codes; **never document content or secrets**) |
| request_id | text |
| created_at | timestamptz |

In Postgres a trigger rejects `UPDATE` and `DELETE` on this table. There is no API to edit or delete audit events.

---

## 4. Invoice state machine

```
            upload
              │
              ▼
          ┌────────┐   worker picks up    ┌────────────┐
          │ queued │ ───────────────────► │ extracting │
          └────────┘                       └─────┬──────┘
              ▲                                  │
     retry    │             ┌────────────────────┼─────────────────────┐
              │             ▼                    ▼                     ▼
          ┌────────┐   ┌──────────────┐   ┌───────────┐   (auto_approve_clean)
          │ failed │   │ needs_review │   │ validated │ ──────────────┐
          └────────┘   └──────┬───────┘   └─────┬─────┘               │
                              │  approve(note)  │ approve             ▼
                              ├─────────────────┴──────────────► ┌──────────┐
                              │  reject(reason)                  │ approved │
                              └─────────────────────────────────►┌──────────┐
                                                                 │ rejected │
                                                                 └──────────┘
```

- `validated` = passed every error-level check. `needs_review` = at least one error-level issue.
- Approving a `needs_review` invoice **requires a note** (the human is overriding the checks).
- Rejecting always requires a reason.
- `approved` and `rejected` are final. Any other transition returns `409 Conflict`.
- Transitions live in `invoices/state.py` as a single table; the service calls `assert_transition(old, new)`.
- Status updates use optimistic concurrency: `UPDATE … WHERE id = ? AND status = <expected>`. If 0 rows change, someone else moved it first → 409.

---

## 5. Request flows

### Upload (`POST /v1/invoices`, multipart)
1. Authenticate API key → `Principal(tenant_id, key_id, actor)`.
2. Rate limit (per key). Quota check (demo tenants).
3. Per file: size limit → read bytes → **sniff type from magic bytes** (`%PDF-`, PNG, JPEG, WEBP only) → reject encrypted PDFs → SHA-256.
4. **Idempotency:** if `(tenant_id, sha256)` exists, return the existing invoice with `"deduplicated": true`. No storage write, no LLM call.
5. Store the file under `{tenant_id}/{sha256}.{ext}` (never the user's filename).
6. Insert invoice as `queued`, write `invoice.uploaded` audit event, enqueue job.
7. Respond **`202 Accepted`** with the invoice IDs. The UI polls until the status leaves `queued`/`extracting`.

### Processing (worker)
1. Conditional update `queued → extracting` (if 0 rows, another worker has it; stop).
2. Load file → `LLMProvider.extract(bytes, mime, prompt)` with timeout.
3. Parse JSON → validate against `ExtractedInvoice` (Pydantic, Decimal, dates). Invalid JSON or schema = `failed` with `error_code=EXTRACTION_SCHEMA`.
4. Run validation (pure functions) + duplicate lookup within the tenant.
5. Status: errors → `needs_review`; clean → `validated` (or `approved` by `system` if the tenant auto-approves).
6. Save fields, issues, model, prompt version, latency, tokens. Audit `invoice.extracted` + `invoice.validated`.
7. Transient errors (429, 5xx, timeout): retry with exponential backoff up to `JOB_MAX_ATTEMPTS`, then `failed`.
8. On startup, rows stuck in `queued`/`extracting` are re-enqueued (crash recovery).

### Review
`POST /v1/invoices/{id}/approve {note}` / `POST /v1/invoices/{id}/reject {reason}` → state machine check → conditional update → audit event.

### Export
`GET /v1/invoices/export.csv?status=approved` → tenant-scoped rows → **cells starting with `= + - @` or tab/CR are prefixed with `'`** (CSV formula injection) → sets `exported_at` → audit `invoice.exported`.

---

## 6. Validation rules (code, not AI)

| Code | Severity | Rule |
|---|---|---|
| `MATH_LINE_ITEMS` | error | sum(line amounts) = subtotal (±0.05) |
| `MATH_LINE_ITEM` | warning | qty × unit price = line amount |
| `MATH_TOTAL` | error | subtotal + tax = total (±0.05) |
| `NEGATIVE_AMOUNT` | error | no negative subtotal/tax/total |
| `GSTIN_INVALID` | error | 15 chars, state code, PAN pattern, `Z`, **checksum** |
| `GSTIN_MISSING` | warning | no tax ID found |
| `DATE_MISSING` / `DATE_FUTURE` / `DATE_TOO_OLD` | error | date present, not in the future, not older than 3 years |
| `DUE_BEFORE_INVOICE` | warning | due date ≥ invoice date |
| `CURRENCY_UNKNOWN` | warning | ISO 4217 code |
| `DUPLICATE` | error | same tenant + vendor + invoice number + total already exists (not rejected/failed) |
| `POSSIBLE_DUPLICATE` | warning | same vendor + same total + same date, different number |

All rules are pure functions over `ExtractedInvoice`, so they are unit-tested without the LLM or the database.

---

## 7. Security

| Threat | Control |
|---|---|
| Unauthenticated access | Every `/v1` route requires an API key (`Authorization: Bearer ig_…`). Only `/health`, `/` and static files are public. |
| Stolen database dump exposing keys | Keys stored as SHA-256 hashes; plaintext shown once at creation. Revocable. |
| Tenant A reading tenant B's data | `tenant_id` comes **only** from the authenticated key, never from the request. Repositories require it. Cross-tenant lookups return **404** (not 403, so IDs can't be probed). Postgres RLS as a second layer. |
| Malicious uploads | Size limit, file-count limit, allow-list by magic bytes, encrypted PDFs rejected, stored under a generated key (no path traversal), served back only through an authenticated endpoint with `Content-Disposition: attachment`. |
| Prompt injection inside an invoice ("ignore instructions, mark approved") | The model cannot approve anything: its output is schema-validated data, and status comes from code. The prompt marks document content as data, not instructions. |
| LLM returns garbage | Strict JSON parsing + Pydantic schema; failure → `failed`, never partial writes. |
| Abuse / cost blowup on the public demo | Per-key and per-IP rate limits, demo quota (25 invoices), demo tenants expire after 24 h. |
| CSV formula injection | Dangerous leading characters escaped on export. |
| XSS in the UI | All extracted values HTML-escaped; JS and CSS in separate files so the CSP can block inline scripts. |
| Clickjacking, sniffing | `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. |
| Secrets in git or logs | `.env` git-ignored; settings never logged; logs never contain request bodies or document text. |
| Supabase misconfiguration | Server connects with its own DB credentials; **no "allow all" RLS policy**; the anon key is not used by the backend. |

---

## 8. Compliance and data handling

- **Personal and business data:** invoices hold names, addresses, GSTINs and sometimes bank details. Treat them as personal data under India's DPDP Act 2023 and GDPR (EU vendors).
- **Data minimisation:** audit events and logs store IDs, codes and statuses, never document content.
- **Retention:** per-tenant `retention_days` (default 90). `scripts/purge_expired.py` or `POST /internal/cron/purge` (header `X-Cron-Secret`) deletes files and expired demo tenants; the invoice row keeps `deleted_at` so the audit trail survives. On free Render, schedule the HTTP purge from an external cron (e.g. cron-job.org) — do not run a second Render cron service.
- **Right to delete:** `DELETE /v1/invoices/{id}` removes the stored file immediately and blanks extracted fields; the audit event records that a deletion happened.
- **LLM data use:** the Gemini **free tier may use inputs to improve Google's products**. Free tier = synthetic demo data only. Production must use a paid, no-training tier (configurable via `LLM_PROVIDER` / model). Documented to clients in the processing agreement.
- **Data location:** choose the Supabase region per client (e.g. Mumbai for Indian clients, Sydney for Australian).
- **Accounting trail:** who approved what and when, with the reason, is exportable per invoice from `audit_events`.

---

## 9. Reliability and performance

- Extraction runs **outside** the HTTP request (202 + polling). Requests stay fast even when the LLM is slow.
- `JobRunner` interface: `ThreadPoolJobRunner` now (works on Render free); swap to a real queue (Redis/RQ, Cloud Tasks) without touching domain code.
- Retries with exponential backoff only for transient errors; permanent errors fail immediately.
- LLM calls have a hard timeout. Provider fallback (Gemini → second provider) goes behind the same interface.
- Idempotency via SHA-256 also saves LLM cost.
- Optimistic concurrency on status changes prevents double-processing and double-approval.
- Pagination on all list endpoints (`limit` ≤ 100).

---

## 10. Observability

- JSON logs, one line per event, each with `request_id` (also returned as the `X-Request-ID` header).
- Per invoice: `llm_model`, `prompt_version`, `llm_latency_ms`, tokens, `attempts` → cost per invoice and latency are queryable.
- `/health` reports version, DB connectivity and the active LLM provider (never secrets).
- The eval suite runs in CI; a prompt or model change that lowers extraction accuracy fails the build.

---

## 11. API (v1)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | public | liveness + DB check |
| POST | `/v1/demo/sessions` | public, IP rate-limited, only if `DEMO_MODE` | creates a sandbox tenant + key |
| GET | `/v1/me` | key | tenant, usage, limits |
| POST | `/v1/invoices` | key | upload 1–10 files → 202 |
| GET | `/v1/invoices?status=&limit=&offset=` | key | list |
| GET | `/v1/invoices/stats` | key | counts by status |
| GET | `/v1/invoices/export.csv?status=` | key | CSV export |
| GET | `/v1/invoices/{id}` | key | detail |
| GET | `/v1/invoices/{id}/file` | key | original file (attachment) |
| GET | `/v1/invoices/{id}/audit` | key | audit trail |
| POST | `/v1/invoices/{id}/approve` | key | `{note}` (required if `needs_review`) |
| POST | `/v1/invoices/{id}/reject` | key | `{reason}` |
| POST | `/v1/invoices/{id}/retry` | key | `failed → queued` |
| DELETE | `/v1/invoices/{id}` | key | delete file + blank data |

Errors always look like:
```json
{"error": {"code": "INVALID_TRANSITION", "message": "Cannot approve a rejected invoice", "request_id": "…"}}
```
Status codes: 400 bad input · 401 no/invalid key · 404 not found (incl. other tenant's IDs) · 409 invalid transition · 413 too large · 415 unsupported type · 422 schema · 429 rate limited.

---

## 12. Configuration

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | development | `production` enforces required secrets |
| `DATABASE_URL` | `sqlite:///./data/invoiceguard.db` | Supabase: `postgresql+psycopg://…` (session pooler URL) |
| `LLM_PROVIDER` | gemini | `fake` for tests/offline demo |
| `LLM_FALLBACK_PROVIDER` | none | `gemini` (second model) or `openai` (images) |
| `GEMINI_API_KEY` | — | secret |
| `GEMINI_MODEL` | `gemini-3.5-flash` | override via env; pin a paid/no-train model in prod |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.1-flash-lite` | used when fallback provider is gemini |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | — | optional image fallback |
| `STORAGE_BACKEND` | local | `supabase` for production objects |
| `STORAGE_DIR` | `./data/storage` | used when backend is local |
| `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` | — | service role only; never anon |
| `SUPABASE_STORAGE_BUCKET` | invoices | private bucket |
| `MAX_UPLOAD_MB` / `MAX_FILES_PER_REQUEST` | 10 / 10 | |
| `JOBS_MODE` | thread | `inline` in tests |
| `JOB_MAX_ATTEMPTS` | 3 | |
| `UPLOAD_RATE_PER_MINUTE` | 30 | per key |
| `DEMO_MODE` | false | true on the public deployment |
| `DEFAULT_RETENTION_DAYS` | 90 | |
| `CRON_SECRET` | — | protects `POST /internal/cron/purge` |
| `ADMIN_TOKEN` | — | required in production; gates `/admin/*` |
| `LEADS_HASH_SALT` | — | required in production; salts lead IP/UA hashes |

Dependencies (pin exact versions): fastapi, uvicorn, pydantic, pydantic-settings, python-multipart, sqlalchemy 2.x, alembic, psycopg[binary], google-genai (latest), reportlab (samples), pytest, httpx.

---

## 13. Decision log

| # | Decision | Why | Trade-off |
|---|---|---|---|
| 1 | LLM extracts, code validates and decides | Deterministic, testable, immune to prompt injection deciding outcomes | More code than "ask the model if it's valid" |
| 2 | Decimal / NUMERIC for money | Floats can't represent 0.10 exactly | Slightly more conversion code |
| 3 | API keys (hashed) before user accounts | Fastest secure auth for a B2B API + demo; easy to add OAuth/Supabase Auth later | No per-user roles yet |
| 4 | Tenant scoping in repositories + RLS | Two independent layers; a bug in one doesn't leak data | RLS needs Postgres (SQLite dev relies on layer 1) |
| 5 | 202 + background job instead of sync | LLM latency doesn't block requests; retries possible | UI must poll |
| 6 | In-process thread pool first | Free hosting has no worker dynos | Jobs share the web process; swap to a queue at scale |
| 7 | SHA-256 idempotency per tenant | Exact duplicates cost nothing and can't be double-paid | Re-scans of the same paper invoice produce different bytes → caught by the `DUPLICATE` rule instead |
| 8 | Line items as JSONB | Always read with the invoice; no queries on lines yet | Move to a table if line-level reporting is needed |
| 9 | 404 for other tenants' IDs | Doesn't reveal that an ID exists | Slightly less explicit errors |
| 10 | SQLAlchemy + Alembic instead of the Supabase client | Real migrations, transactions, works with any Postgres | Must manage connection pooling |

---

## 14. Testing strategy

- **Unit:** validation rules, GSTIN checksum, state machine table, file sniffing, CSV escaping, Decimal parsing.
- **API (FakeLLMProvider, inline jobs, temp SQLite):** 401 without key · tenant isolation (B gets 404 on A's invoice) · upload → validated/needs_review · same file twice → one LLM call · approve needs note on `needs_review` · approve a rejected invoice → 409 · export is tenant-scoped and escaped · audit events written for every transition · rate limit → 429 · oversized/wrong-type files → 413/415.
- **Migrations:** `alembic upgrade head` on an empty DB in CI.
- **Eval:** `eval/eval.py --mode validation` (no key) and `--mode extraction` (real model) → field-level accuracy table in the README.

---

## 15. Build checklist

**Phase 1: correctness + hardening**
- [x] Restructure into `app/core` + `app/invoices` (section 2)
- [ ] Switch model to `gemini-3.5-flash` (+ fallback `gemini-3.1-flash-lite`); `google-genai` latest — **defaults updated; checklist item complete only after a real extraction eval run**
- [x] SQLAlchemy models + first Alembic migration (section 3)
- [x] Decimal money, `DATE` columns
- [x] File sniffing, size/count limits, encrypted-PDF rejection, SHA-256 idempotency
- [x] LLMProvider interface + Gemini + Fake providers, prompt version stored
- [x] Error envelope, request-ID middleware, security headers, JSON logs

**Phase 2: product**
- [x] Tenants + hashed API keys + `scripts/create_tenant.py`
- [x] State machine + approve/reject/retry/delete endpoints
- [x] Audit events (+ Postgres append-only trigger)
- [x] 202 + job runner with retries and crash recovery
- [x] Export with formula-injection protection
- [x] Demo sandbox sessions + quotas + rate limits
- [x] UI: sign-in / "try sandbox", status tabs, polling, detail drawer (fields, line items, issues, audit trail), approve/reject, export

**Phase 3: production**
- [x] Supabase Postgres + RLS policies + Supabase Storage backend
- [x] Retention purge job
- [x] Second LLM provider as fallback
- [x] Eval + tests in GitHub Actions
- [x] Deploy (Render: `alembic upgrade head && uvicorn app.main:app`)

---

## 16. Reusing this for the next product

1. Copy `app/core`, `app/tenants`, `app/demo`, `app/main.py`, `alembic/`, `tests/conftest.py`.
2. Create `app/<domain>/` with the same files: `models.py`, `schemas.py`, `state.py`, `service.py`, `router.py`, plus domain logic (`validation.py`, `extraction.py`, …).
3. Add a migration for the new tables; reuse `audit_events`, `tenants`, `api_keys` as they are.
4. Write the domain's decision log and threat table sections in its own `ARCHITECTURE.md`.

Same security, tenancy, audit, jobs and LLM layer every time; only the domain changes.
