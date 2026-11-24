from functools import lru_cache
from typing import Any, Literal

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.supabase_client import (
    SupabaseAPIError,
    SupabaseServiceClient,
    get_supabase_client,
)

UserRole = Literal["superadmin", "accounting_firm", "client_company"]
_VALID_ROLES: tuple[UserRole, ...] = ("superadmin", "accounting_firm", "client_company")


class AuthenticatedUser(BaseModel):
    id: str
    email: str | None = None
    role: UserRole
    full_name: str | None = None
    firm_id: str | None = None
    company_id: str | None = None


@lru_cache(maxsize=8)
def _get_jwk_client(jwks_url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(jwks_url)


def _get_signing_key(token: str, jwks_url: str) -> Any:
    jwk_client = _get_jwk_client(jwks_url)
    return jwk_client.get_signing_key_from_jwt(token).key


def verify_jwt_token(
    token: str,
    settings: Settings | None = None,
    supabase: SupabaseServiceClient | None = None,
) -> dict[str, Any]:
    active_settings = settings or get_settings()

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token JWT invalido.",
        ) from exc

    alg = header.get("alg", "")

    if alg in ("RS256", "ES256"):
        try:
            signing_key = _get_signing_key(token, active_settings.jwks_url)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No se pudo obtener la clave de verificacion JWT.",
            ) from exc

        try:
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=["RS256", "ES256"],
                audience="authenticated",
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token JWT expirado.",
            ) from exc
        except jwt.InvalidAudienceError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Audiencia JWT invalida.",
            ) from exc
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token JWT invalido.",
            ) from exc

        return dict(claims)

    if alg == "HS256" and active_settings.supabase_jwt_secret:
        try:
            claims = jwt.decode(
                token,
                active_settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token JWT expirado.",
            ) from exc
        except jwt.InvalidAudienceError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Audiencia JWT invalida.",
            ) from exc
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token JWT invalido.",
            ) from exc

        return dict(claims)

    if alg == "HS256" and not active_settings.supabase_jwt_secret:
        active_supabase = supabase or get_supabase_client()
        try:
            auth_user = active_supabase.get_auth_user(token)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token JWT no autorizado.",
            ) from exc

        return {
            "sub": auth_user.get("id"),
            "email": auth_user.get("email"),
            "role": "authenticated",
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Algoritmo JWT no permitido.",
    )


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    supabase: SupabaseServiceClient = Depends(get_supabase_client),
) -> AuthenticatedUser:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales Bearer requeridas.",
        )

    claims = verify_jwt_token(
        credentials.credentials,
        settings=get_settings(),
        supabase=supabase,
    )

    user_id = str(claims.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token JWT sin identificador de usuario.",
        )

    profile = supabase.get_user_profile(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perfil de usuario no registrado.",
        )

    role = profile.get("role")
    if role not in _VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Rol de usuario no autorizado.",
        )

    firm_id = profile.get("firm_id")
    company_id = profile.get("company_id")

    if role == "accounting_firm":
        if not firm_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Usuario de firma contable sin firm_id asignado.",
            )
        firm = supabase.get_firm(str(firm_id))
        if not firm or not firm.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La firma contable se encuentra inactiva.",
            )

    if role == "client_company":
        if not company_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Usuario de empresa sin company_id asignado.",
            )
        company = supabase.get_company(str(company_id))
        if not company or not company.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La empresa cliente se encuentra inactiva.",
            )

    return AuthenticatedUser(
        id=user_id,
        email=claims.get("email"),
        role=role,
        full_name=profile.get("full_name"),
        firm_id=str(firm_id) if firm_id else None,
        company_id=str(company_id) if company_id else None,
    )


def require_superadmin(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if current_user.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso exclusivo para superadmin.",
        )
    return current_user


def require_accounting_firm(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if current_user.role not in ("accounting_firm", "superadmin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso restringido a firmas contables autorizadas.",
        )
    return current_user
