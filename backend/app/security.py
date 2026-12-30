from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)

CLASSIFICATION_LABELS: dict[int, str] = {
    1: "public",
    2: "internal",
    3: "confidential",
    4: "restricted",
}

CLASSIFICATION_BY_NAME: dict[str, int] = {v: k for k, v in CLASSIFICATION_LABELS.items()}

KNOWN_ROLES = ("admin", "executive", "manager", "engineer", "hr", "finance", "viewer")
KNOWN_DEPARTMENTS = ("executive", "engineering", "hr", "finance", "sales", "general")


@dataclass(frozen=True)
class Principal:
    """Immutable authenticated user context derived exclusively from a verified JWT."""

    user_id: UUID
    tenant_id: str
    tenant_name: str
    email: str
    full_name: str
    roles: tuple[str, ...]
    department: str
    clearance_level: int

    @property
    def is_admin(self) -> bool:
        return "admin" in self.roles


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(principal: Principal, settings: Settings | None = None) -> tuple[str, int]:
    cfg = settings or get_settings()
    expires_seconds = cfg.jwt_expire_minutes * 60
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(principal.user_id),
        "tenant_id": principal.tenant_id,
        "tenant_name": principal.tenant_name,
        "email": principal.email,
        "full_name": principal.full_name,
        "roles": list(principal.roles),
        "department": principal.department,
        "clearance_level": int(principal.clearance_level),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_seconds)).timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)
    return token, expires_seconds


def decode_access_token(token: str, settings: Settings | None = None) -> Principal:
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])
        user_id = UUID(str(payload["sub"]))
        tenant_id = str(payload["tenant_id"]).strip()
        if not tenant_id:
            raise ValueError("Missing tenant_id claim")
        roles_raw = payload.get("roles", [])
        roles = tuple(str(r).strip().lower() for r in roles_raw if str(r).strip())
        clearance = int(payload.get("clearance_level", 1))
        if clearance < 1 or clearance > 4:
            raise ValueError("Invalid clearance_level claim")
        return Principal(
            user_id=user_id,
            tenant_id=tenant_id,
            tenant_name=str(payload.get("tenant_name", tenant_id)),
            email=str(payload.get("email", "")),
            full_name=str(payload.get("full_name", "")),
            roles=roles or ("viewer",),
            department=str(payload.get("department", "general")).strip().lower(),
            clearance_level=clearance,
        )
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(credentials.credentials, settings=settings)


def normalize_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: list[str] = []
    for raw in values:
        item = raw.strip().lower()
        if item and item not in seen:
            seen.append(item)
    return seen
