"""Idempotent multi-tenant demo dataset seeder for VaultRAG."""

import asyncio
from uuid import UUID

import asyncpg
from pgvector.asyncpg import register_vector

from app.config import Settings, get_settings
from app.db import apply_rls_context
from app.providers.embeddings import get_embedding_provider
from app.security import Principal, hash_password
from app.services.ingestion import DuplicateDocumentError, ingest_document

DEMO_PASSWORD = "demo-password-123"

TENANTS = [
    {
        "id": "acme",
        "name": "Acme Corp",
        "description": "Primary enterprise tenant demonstrating full intra-tenant RBAC and clearance tiers.",
    },
    {
        "id": "globex",
        "name": "Globex Inc",
        "description": "Second isolated tenant proving zero cross-tenant leakage even for admins.",
    },
]

DEMO_USERS = [
    {
        "tenant_id": "acme",
        "email": "alice@acme.demo",
        "full_name": "Alice Mercer",
        "roles": ["admin", "executive"],
        "department": "executive",
        "clearance_level": 4,
    },
    {
        "tenant_id": "acme",
        "email": "bob@acme.demo",
        "full_name": "Bob Tanaka",
        "roles": ["engineer"],
        "department": "engineering",
        "clearance_level": 2,
    },
    {
        "tenant_id": "acme",
        "email": "carol@acme.demo",
        "full_name": "Carol Okafor",
        "roles": ["hr"],
        "department": "hr",
        "clearance_level": 4,
    },
    {
        "tenant_id": "acme",
        "email": "dave@acme.demo",
        "full_name": "Dave Morales",
        "roles": ["finance"],
        "department": "finance",
        "clearance_level": 3,
    },
    {
        "tenant_id": "acme",
        "email": "eve@acme.demo",
        "full_name": "Eve Laurent",
        "roles": ["viewer"],
        "department": "general",
        "clearance_level": 1,
    },
    {
        "tenant_id": "globex",
        "email": "frank@globex.demo",
        "full_name": "Frank Lindqvist",
        "roles": ["admin", "executive"],
        "department": "executive",
        "clearance_level": 4,
    },
    {
        "tenant_id": "globex",
        "email": "grace@globex.demo",
        "full_name": "Grace Patel",
        "roles": ["engineer"],
        "department": "engineering",
        "clearance_level": 2,
    },
]

SEED_DOCUMENTS = [
    {
        "tenant_id": "acme",
        "owner_email": "alice@acme.demo",
        "title": "Acme Public Onboarding Handbook",
        "source_filename": "acme_onboarding_handbook.md",
        "classification_level": 1,
        "allowed_roles": [],
        "allowed_departments": [],
        "content": (
            "# Welcome to Acme Corp\n\n"
            "Acme Corp builds cloud reliability software for global engineering teams. "
            "Standard working hours are flexible across time zones with core collaboration "
            "hours from 10:00 AM to 2:00 PM UTC.\n\n"
            "## Benefits & Time Off\n\n"
            "All full-time employees receive 25 days of paid vacation per year plus regional "
            "public holidays. New hires also receive a USD 1,500 home office stipend and an "
            "annual USD 2,000 learning budget for conferences, books, or certifications.\n\n"
            "## Security Basics\n\n"
            "Single sign-on (SSO) and hardware MFA are required for all internal services. "
            "Never paste confidential customer records or compensation spreadsheets into "
            "unapproved external tools."
        ),
    },
    {
        "tenant_id": "acme",
        "owner_email": "bob@acme.demo",
        "title": "API Architecture & Deployment Runbook",
        "source_filename": "api_architecture_runbook.md",
        "classification_level": 2,
        "allowed_roles": ["engineer", "admin"],
        "allowed_departments": ["engineering", "executive"],
        "content": (
            "# Acme Core API Architecture\n\n"
            "The Acme platform runs on Kubernetes using stateless FastAPI microservices backed "
            "by PostgreSQL 16 with pgvector and Redis Streams. Average p99 latency across "
            "production gateways is 42 ms.\n\n"
            "## Deployment Procedure\n\n"
            "Production releases use blue-green rollouts triggered from protected main branch "
            "tags. Before shifting traffic, engineers must verify Prometheus error rate stays "
            "below 0.1% for 15 minutes and confirm database migrations are backward compatible.\n\n"
            "## On-Call Escalation\n\n"
            "Severity-1 incidents page the primary backend engineer within 2 minutes and "
            "escalate to the VP of Engineering if unacknowledged after 10 minutes."
        ),
    },
    {
        "tenant_id": "acme",
        "owner_email": "carol@acme.demo",
        "title": "Q4 Compensation Review & Workforce Restructuring Plan",
        "source_filename": "q4_compensation_layoff_plan.md",
        "classification_level": 4,
        "allowed_roles": ["hr", "admin"],
        "allowed_departments": ["hr", "executive"],
        "content": (
            "# RESTRICTED: Q4 Workforce Restructuring & Compensation Plan\n\n"
            "This memo is strictly restricted to HR leadership and Tenant Executives. "
            "Under Project Birch, Acme Corp plans to consolidate the legacy billing unit, "
            "affecting 18 full-time roles scheduled for notification on November 12.\n\n"
            "## Severance & Retention Budget\n\n"
            "Approved severance packages cover 14 weeks of base salary plus 6 months of "
            "continued healthcare benefits. Critical platform engineers receive a USD 25,000 "
            "retention bonus vested over 12 months.\n\n"
            "## Executive Bonus Pool\n\n"
            "The FY26 executive variable bonus pool is capped at USD 1.8 million, conditional "
            "on hitting the 22% operating margin target in Q4."
        ),
    },
    {
        "tenant_id": "acme",
        "owner_email": "dave@acme.demo",
        "title": "Annual Budget & Q4 Revenue Forecast",
        "source_filename": "fy26_budget_forecast.md",
        "classification_level": 3,
        "allowed_roles": ["finance", "executive", "admin"],
        "allowed_departments": ["finance", "executive"],
        "content": (
            "# CONFIDENTIAL: FY26 Annual Budget & Revenue Forecast\n\n"
            "Acme Corp projects USD 84.5 million in Annual Recurring Revenue (ARR) by the end "
            "of Q4, representing 31% year-over-year growth. Net dollar retention across "
            "enterprise accounts currently stands at 119%.\n\n"
            "## Operating Expenses\n\n"
            "Total cloud infrastructure spend is forecasted at USD 6.2 million for the fiscal "
            "year, down 14% after migrating analytics workloads to reserved instances. "
            "Quarterly gross margin is tracking at 78.4%.\n\n"
            "## Cash Runway\n\n"
            "Cash and marketable securities total USD 41.0 million, giving Acme over 36 months "
            "of operating runway under the base case scenario."
        ),
    },
    {
        "tenant_id": "acme",
        "owner_email": "bob@acme.demo",
        "title": "Incident Postmortem: Payment Gateway Outage",
        "source_filename": "postmortem_payment_gateway.md",
        "classification_level": 2,
        "allowed_roles": ["engineer", "finance", "admin"],
        "allowed_departments": ["engineering", "finance", "executive"],
        "content": (
            "# Incident Postmortem — INC-2026-0419\n\n"
            "On April 19, checkout payment webhooks experienced a 28-minute outage between "
            "14:02 UTC and 14:30 UTC, delaying 412 customer invoices totaling USD 96,400.\n\n"
            "## Root Cause\n\n"
            "An upstream TLS certificate rotation mismatched a pinned intermediate thumbprint "
            "inside the payment-worker service. Retries backed up the dead-letter queue until "
            "the updated bundle was deployed.\n\n"
            "## Action Items\n\n"
            "Engineering removed manual certificate pinning in favor of automated ACME "
            "renewal alerts 30 days before expiry. Finance reconciled all delayed invoices "
            "with zero duplicate charges."
        ),
    },
    {
        "tenant_id": "globex",
        "owner_email": "grace@globex.demo",
        "title": "Globex Product Roadmap 2027",
        "source_filename": "globex_roadmap_2027.md",
        "classification_level": 2,
        "allowed_roles": ["engineer", "admin"],
        "allowed_departments": ["engineering", "executive"],
        "content": (
            "# Globex Inc Product Roadmap\n\n"
            "Globex focuses on autonomous industrial robotics telemetry. Our 2027 roadmap "
            "prioritizes edge anomaly detection firmware, zero-touch factory provisioning, "
            "and a Rust-based MQTT broker supporting 2 million concurrent sensors.\n\n"
            "## API & Latency Targets\n\n"
            "Edge gateways target sub-15 ms ingest latency and 99.99% telemetry durability "
            "across intermittent satellite links."
        ),
    },
    {
        "tenant_id": "globex",
        "owner_email": "frank@globex.demo",
        "title": "Globex Secret Merger Memo — Project Helios",
        "source_filename": "globex_project_helios_merger.md",
        "classification_level": 4,
        "allowed_roles": ["admin", "executive"],
        "allowed_departments": ["executive"],
        "content": (
            "# STRICTLY RESTRICTED: Project Helios Acquisition Memo\n\n"
            "Globex Inc has signed a confidential non-binding letter of intent to acquire "
            "NordicGrid Robotics for EUR 140 million in cash and equity. Target closing date "
            "is February 15, 2027.\n\n"
            "## Forecast & Restructuring Note\n\n"
            "Combined Q4 revenue forecast exceeds USD 112 million. Executive retention "
            "compensation packages totaling USD 4.5 million are escrowed under Project Helios. "
            "This information must NEVER be accessible outside Globex executive leadership."
        ),
    },
]


async def seed_database(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    embedding_provider = get_embedding_provider(cfg)

    # Admin connection creates tenants and users.
    admin_conn = await asyncpg.connect(dsn=cfg.admin_database_url)
    user_map: dict[str, Principal] = {}
    try:
        tenant_names = {t["id"]: t["name"] for t in TENANTS}
        for tenant in TENANTS:
            await admin_conn.execute(
                """
                INSERT INTO tenants (id, name, description)
                VALUES ($1, $2, $3)
                ON CONFLICT (id) DO UPDATE
                SET name = EXCLUDED.name, description = EXCLUDED.description
                """,
                tenant["id"],
                tenant["name"],
                tenant["description"],
            )

        pw_hash = hash_password(DEMO_PASSWORD)
        for u in DEMO_USERS:
            row = await admin_conn.fetchrow(
                """
                INSERT INTO users (
                    tenant_id, email, full_name, password_hash,
                    roles, department, clearance_level, is_demo
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, true)
                ON CONFLICT (email) DO UPDATE
                SET
                    full_name = EXCLUDED.full_name,
                    roles = EXCLUDED.roles,
                    department = EXCLUDED.department,
                    clearance_level = EXCLUDED.clearance_level,
                    is_demo = true
                RETURNING id
                """,
                u["tenant_id"],
                u["email"],
                u["full_name"],
                pw_hash,
                u["roles"],
                u["department"],
                u["clearance_level"],
            )
            user_map[u["email"]] = Principal(
                user_id=UUID(str(row["id"])),
                tenant_id=u["tenant_id"],
                tenant_name=tenant_names[u["tenant_id"]],
                email=u["email"],
                full_name=u["full_name"],
                roles=tuple(u["roles"]),
                department=u["department"],
                clearance_level=u["clearance_level"],
            )
    finally:
        await admin_conn.close()

    # Ingest documents using the RLS-enforced app_user connection so seed respects real policies!
    app_conn = await asyncpg.connect(dsn=cfg.database_url)
    await register_vector(app_conn)
    inserted = 0
    skipped = 0
    try:
        for doc in SEED_DOCUMENTS:
            owner = user_map[doc["owner_email"]]
            async with app_conn.transaction():
                await apply_rls_context(app_conn, owner)
                try:
                    await ingest_document(
                        app_conn,
                        owner,
                        embedding_provider,
                        cfg,
                        title=doc["title"],
                        text=doc["content"],
                        source_filename=doc["source_filename"],
                        content_type="text/markdown",
                        classification_level=doc["classification_level"],
                        allowed_roles=doc["allowed_roles"],
                        allowed_departments=doc["allowed_departments"],
                        request_id="seed-init",
                        record_audit=True,
                    )
                    inserted += 1
                except DuplicateDocumentError:
                    skipped += 1
    finally:
        await app_conn.close()

    print(
        f"[seed] Complete: {len(TENANTS)} tenants, {len(DEMO_USERS)} demo users, "
        f"{inserted} documents inserted, {skipped} already present."
    )


if __name__ == "__main__":
    asyncio.run(seed_database())
