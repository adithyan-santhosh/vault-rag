# VaultRAG — Permission-Aware Multi-Tenant RAG Service

> *"Built a multi-tenant RAG service with role-based retrieval filtering and audit logging, preventing cross-tenant data leakage by design."*

VaultRAG is an end-to-end, production-style Retrieval-Augmented Generation (RAG) system where every chunk carries access metadata, retrieval enforces tenant isolation and RBAC **before anything reaches the LLM**, PostgreSQL **Row-Level Security (RLS)** acts as a database-level backstop, and every action is recorded in a **tamper-evident, SHA-256 hash-chained audit log**.

---

## Architecture

```text
React + Vite UI (Persona Switcher, Playground, Docs/ACLs, Audit Log, Isolation Compare)
        │  Bearer JWT (tenant_id, roles, department, clearance_level)
        ▼
FastAPI Backend
        │  1. Verify JWT -> immutable Principal (never trusts body/query tenant claims)
        │  2. Open transaction as least-privilege `app_user` (NOBYPASSRLS)
        │  3. SET LOCAL app.current_tenant_id, app.current_roles, app.current_department, ...
        ▼
PostgreSQL 16 + pgvector
        │  - ENABLE + FORCE ROW LEVEL SECURITY on documents, document_chunks, audit_logs
        │  - Pre-retrieval ACL filter applied BEFORE vector LIMIT top_k (no starvation)
        │  - Append-only audit_logs (REVOKE UPDATE/DELETE + immutable trigger + hash chain)
        ▼
Pluggable LLM Provider (Local Extractive / OpenAI / Gemini)
        │  Receives ONLY authorized [C1], [C2], ... chunks under strict grounding prompt
        ▼
Grounded Cited Response + Immutable Audit Event ID
```

---

## Defense-in-Depth Guarantees

1. **Identity Isolation (`backend/app/security.py`)**
   - Signed JWTs carry `sub`, `tenant_id`, `roles`, `department`, and `clearance_level` (`1=public`, `2=internal`, `3=confidential`, `4=restricted`).
   - Tenant and permission claims are never accepted from request bodies or query strings.
2. **Database-Level Row-Level Security (`backend/migrations/002_rls_and_audit.sql`)**
   - Runtime traffic connects as `app_user` (`NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`).
   - Transaction-local `set_config(..., true)` claims expire automatically at transaction end, preventing connection-pool bleed.
   - Unset session context **fails closed** (returns zero rows).
   - Even a raw `SELECT * FROM document_chunks` with **no `WHERE` clause** cannot return another tenant's or unauthorized role's rows.
3. **Pre-Retrieval Filtering & Strict Prompt Boundary (`services/retrieval.py`, `services/rag.py`)**
   - ACL columns (`tenant_id`, `classification_level`, `allowed_roles`, `allowed_departments`) are denormalized onto every chunk for join-free pre-filtering **before `LIMIT top_k`**.
   - Updating a document's ACL syncs both `documents` and `document_chunks` atomically.
   - Tenant admins have full visibility inside their own tenant only — **never** across tenants.
   - Missing, unauthorized, and cross-tenant document IDs all return `404 Not Found` uniformly to avoid existence leakage.
4. **Tamper-Evident Audit Logging (`services/audit.py`)**
   - Records `query`, `document_upload`, `document_acl_update`, `document_delete`, `access_denied`, and `auth_login` with actor claim snapshots, retrieved chunk/document IDs, similarity scores, latency, and `request_id`.
   - `UPDATE` and `DELETE` on `audit_logs` are revoked from `app_user` **and** blocked for all roles via a database trigger.
   - Per-tenant SHA-256 hash chaining (`prev_hash` → `row_hash`, serialized via `pg_advisory_xact_lock`) powers `GET /api/audit/verify`.

### Security Tradeoff Note (`DEMO_SHOW_FILTER_STATS`)
The query service computes an aggregate integer `filtered_out_count` (same-tenant only — never IDs, titles, or content) for internal audit logging. To keep the demo UI instructive, `DEMO_SHOW_FILTER_STATS=true` exposes that aggregate count to non-admin users. In strict production environments, set both `DEMO_MODE=false` and `DEMO_SHOW_FILTER_STATS=false` so non-admins cannot infer the existence of restricted documents via count side-channels.

---

## Quickstart (Zero External API Keys Needed)

```bash
cp .env.example .env
docker compose up --build -d
```

- **Web UI:** http://localhost:5173
- **API Docs (Swagger):** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/api/health

On startup, the backend automatically runs SQL migrations, creates the least-privilege `app_user` role, and seeds two completely isolated demo tenants (all demo accounts share password `demo-password-123`):

| Tenant | Persona | Role(s) | Dept | Clearance |
|---|---|---|---|---|
| `acme` | `alice@acme.demo` | `admin`, `executive` | `executive` | L4 restricted |
| `acme` | `bob@acme.demo` | `engineer` | `engineering` | L2 internal |
| `acme` | `carol@acme.demo` | `hr` | `hr` | L4 restricted |
| `acme` | `dave@acme.demo` | `finance` | `finance` | L3 confidential |
| `acme` | `eve@acme.demo` | `viewer` | `general` | L1 public |
| `globex` | `frank@globex.demo` | `admin`, `executive` | `executive` | L4 restricted |
| `globex` | `grace@globex.demo` | `engineer` | `engineering` | L2 internal |

---

## Switching to OpenAI or Gemini

VaultRAG runs offline out-of-the-box using deterministic normalized feature-hashing embeddings (`local-hash-ngram-v1-384`) and a grounded extractive answer synthesizer (`local-extractive-v1`). To switch providers, update `.env` and reset the DB if `EMBEDDING_DIM` changes:

```env
# OpenAI
EMBEDDING_PROVIDER=openai
LLM_PROVIDER=openai
EMBEDDING_DIM=1536
OPENAI_API_KEY=sk-...

# OR Google Gemini
EMBEDDING_PROVIDER=gemini
LLM_PROVIDER=gemini
EMBEDDING_DIM=768
GEMINI_API_KEY=...
```

---

## Running the Automated Security & Integration Tests

```bash
docker compose exec backend pytest -v
```

The test suite runs against live PostgreSQL 16 + `pgvector` and verifies:
- `app_user` cannot bypass RLS (`rolsuper = false`, `rolbypassrls = false`)
- Unset session context fails closed (0 rows)
- Raw `SELECT * FROM document_chunks` without a `WHERE` clause never leaks cross-tenant or unauthorized rows
- Cross-tenant `INSERT` is blocked by RLS; cross-tenant document endpoints return `404`
- Pre-filtering prevents top-k starvation when higher-similarity restricted docs exist
- ACL revocation takes effect immediately on search and direct fetch
- Spy LLM asserts zero unauthorized chunk text ever enters the prompt
- `audit_logs` rejects `UPDATE`/`DELETE`, verifies cleanly via SHA-256 chain, and detects tampering

---

## API Overview

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | DB connection, `rls_role`, `rls_bypass_disabled`, active providers |
| `POST` | `/api/auth/login` | Email/password login returning signed JWT |
| `POST` | `/api/auth/demo-login` | Persona switcher (`DEMO_MODE=true` only) |
| `GET` | `/api/auth/demo-personas` | Lists seeded demo personas |
| `GET` | `/api/documents` | Lists documents visible under current RLS context |
| `POST` | `/api/documents` | Ingest raw text/markdown with ACL tags |
| `POST` | `/api/documents/upload` | Upload `.txt`, `.md`, or `.pdf` with ACL tags |
| `GET` | `/api/documents/{id}` | Document detail & chunks (`404` if unauthorized/cross-tenant) |
| `PATCH` | `/api/documents/{id}/acl` | Atomically update ACL on document + all chunks (admin/owner) |
| `DELETE` | `/api/documents/{id}` | Delete document & chunks (admin/owner) |
| `POST` | `/api/query` | Permission-aware RAG query with citations & audit event ID |
| `GET` | `/api/audit` | Searchable, tenant-scoped audit log (admins see tenant; others see self) |
| `GET` | `/api/audit/verify` | Verify per-tenant SHA-256 audit hash chain (admin only) |