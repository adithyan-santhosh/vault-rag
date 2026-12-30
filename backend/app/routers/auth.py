"""Authentication endpoints: credential login, demo persona switcher, and /me."""

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.config import Settings, get_settings
from app.db import anonymous_connection, apply_rls_context
from app.schemas import (
    DemoLoginRequest,
    DemoPersonasResponse,
    LoginRequest,
    TokenResponse,
    UserProfile,
)
from app.security import (
    Principal,
    create_access_token,
    get_current_principal,
    verify_password,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _principal_from_row(row) -> Principal:
    return Principal(
        user_id=row["id"],
        tenant_id=row["tenant_id"],
        tenant_name=row["tenant_name"],
        email=row["email"],
        full_name=row["full_name"],
        roles=tuple(row["roles"]),
        department=row["department"],
        clearance_level=int(row["clearance_level"]),
    )


@router.get("/demo-personas", response_model=DemoPersonasResponse)
async def get_demo_personas(settings: Settings = Depends(get_settings)) -> DemoPersonasResponse:
    if not settings.demo_mode:
        return DemoPersonasResponse(demo_mode=False, personas=[])
    async with anonymous_connection() as conn:
        rows = await conn.fetch("SELECT * FROM list_demo_personas()")
    return DemoPersonasResponse(
        demo_mode=True,
        personas=[UserProfile.from_row(row) for row in rows],
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    async with anonymous_connection() as conn:
        row = await conn.fetchrow("SELECT * FROM lookup_user_for_auth($1)", body.email.strip())
        if row is None or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        principal = _principal_from_row(row)
        token, expires_in = create_access_token(principal, settings=settings)

        # Record login event inside the authenticated user's RLS context.
        await apply_rls_context(conn, principal)
        await record_audit_event(
            conn,
            principal,
            action="auth_login",
            status="ok",
            resource_type="session",
            request_id=getattr(request.state, "request_id", None),
            metadata={"method": "password"},
        )

    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserProfile.from_row(row),
    )


@router.post("/demo-login", response_model=TokenResponse)
async def demo_login(
    body: DemoLoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    if not settings.demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is disabled in this environment",
        )

    async with anonymous_connection() as conn:
        row = await conn.fetchrow("SELECT * FROM lookup_user_for_auth($1)", body.email.strip())
        if row is None or not row["is_demo"]:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demo persona not found",
            )
        principal = _principal_from_row(row)
        token, expires_in = create_access_token(principal, settings=settings)

        await apply_rls_context(conn, principal)
        await record_audit_event(
            conn,
            principal,
            action="auth_login",
            status="ok",
            resource_type="session",
            request_id=getattr(request.state, "request_id", None),
            metadata={"method": "demo_switch"},
        )

    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserProfile.from_row(row),
    )


@router.get("/me", response_model=UserProfile)
async def get_me(principal: Principal = Depends(get_current_principal)) -> UserProfile:
    return UserProfile(
        id=principal.user_id,
        tenant_id=principal.tenant_id,
        tenant_name=principal.tenant_name,
        email=principal.email,
        full_name=principal.full_name,
        roles=list(principal.roles),
        department=principal.department,
        clearance_level=principal.clearance_level,
        clearance_label={1: "public", 2: "internal", 3: "confidential", 4: "restricted"}.get(
            principal.clearance_level, "unknown"
        ),
    )
