from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.security import CLASSIFICATION_LABELS


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class DemoLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)


class UserProfile(BaseModel):
    id: UUID
    tenant_id: str
    tenant_name: str
    email: str
    full_name: str
    roles: list[str]
    department: str
    clearance_level: int
    clearance_label: str

    @classmethod
    def from_row(cls, row: Any) -> "UserProfile":
        level = int(row["clearance_level"])
        return cls(
            id=row["id"],
            tenant_id=row["tenant_id"],
            tenant_name=row["tenant_name"],
            email=row["email"],
            full_name=row["full_name"],
            roles=list(row["roles"]),
            department=row["department"],
            clearance_level=level,
            clearance_label=CLASSIFICATION_LABELS.get(level, "unknown"),
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class DemoPersonasResponse(BaseModel):
    demo_mode: bool
    personas: list[UserProfile]


class DocumentCreateTextRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1, max_length=500_000)
    source_filename: str | None = Field(default=None, max_length=255)
    classification_level: int = Field(default=2, ge=1, le=4)
    allowed_roles: list[str] = Field(default_factory=list)
    allowed_departments: list[str] = Field(default_factory=list)


class DocumentACLUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    classification_level: int = Field(..., ge=1, le=4)
    allowed_roles: list[str] = Field(default_factory=list)
    allowed_departments: list[str] = Field(default_factory=list)


class DocumentResponse(BaseModel):
    id: UUID
    tenant_id: str
    owner_id: UUID
    title: str
    source_filename: str
    content_type: str
    raw_size_bytes: int
    chunk_count: int
    classification_level: int
    classification_label: str
    allowed_roles: list[str]
    allowed_departments: list[str]
    created_at: datetime
    updated_at: datetime
    can_manage: bool = False


class DocumentChunkResponse(BaseModel):
    id: UUID
    chunk_index: int
    content: str
    token_count: int
    classification_level: int
    classification_label: str
    allowed_roles: list[str]
    allowed_departments: list[str]


class DocumentDetailResponse(DocumentResponse):
    chunks: list[DocumentChunkResponse]


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    min_similarity: float = Field(default=0.08, ge=0.0, le=1.0)

    @field_validator("query")
    @classmethod
    def strip_query(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Query must contain at least 2 non-whitespace characters")
        return cleaned


class CitedChunk(BaseModel):
    citation: str
    chunk_id: UUID
    document_id: UUID
    document_title: str
    source_filename: str
    chunk_index: int
    content: str
    similarity: float
    classification_level: int
    classification_label: str
    allowed_roles: list[str]
    allowed_departments: list[str]


class QueryResponse(BaseModel):
    request_id: str
    audit_event_id: UUID
    query: str
    answer: str
    citations: list[CitedChunk]
    total_returned: int
    filtered_out_count: int | None = None
    filter_stats_note: str | None = None
    provider_used: str
    embedding_model: str
    latency_ms: float
    security_context: dict[str, Any]


class AuditLogEntry(BaseModel):
    id: int
    event_id: UUID
    tenant_id: str
    user_id: UUID | None
    user_email: str | None
    roles_snapshot: list[str]
    department_snapshot: str
    clearance_snapshot: int
    action: str
    status: str
    resource_type: str | None
    resource_id: str | None
    query_text: str | None
    retrieved_chunk_ids: list[UUID]
    retrieved_document_ids: list[UUID]
    similarity_scores: list[float]
    denied_candidates_count: int
    provider_used: str | None
    latency_ms: float | None
    request_id: str | None
    metadata: dict[str, Any]
    prev_hash: str
    row_hash: str
    created_at: datetime


class AuditListResponse(BaseModel):
    items: list[AuditLogEntry]
    total: int
    limit: int
    offset: int


class AuditVerifyResponse(BaseModel):
    tenant_id: str
    verified: bool
    checked_entries: int
    broken_at_id: int | None = None
    message: str


class HealthResponse(BaseModel):
    status: str
    database: str
    rls_role: str
    rls_bypass_disabled: bool
    embedding_provider: str
    llm_provider: str
    demo_mode: bool
