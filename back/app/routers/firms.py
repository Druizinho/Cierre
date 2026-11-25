"""FastAPI router for superadmin management of accounting firms."""

from __future__ import annotations

from typing import Any

try:
    from fastapi import APIRouter, Depends, HTTPException, status

    FASTAPI_AVAILABLE = True
except ImportError:
    APIRouter = None  # type: ignore[assignment]
    Depends = None  # type: ignore[assignment]
    HTTPException = RuntimeError  # type: ignore[assignment,misc]
    status = None  # type: ignore[assignment]
    FASTAPI_AVAILABLE = False

if FASTAPI_AVAILABLE:
    from app.core.auth import AuthenticatedUser, require_superadmin
    from app.core.supabase_client import (
        SupabaseAPIError,
        SupabaseServiceClient,
        get_supabase_client,
    )
    from app.schemas.statement import (
        FirmCreate,
        FirmResponse,
        FirmUpdate,
        UserProfileCreate,
        UserProfileResponse,
        UserProfileUpdate,
    )

    router = APIRouter(prefix="/api/firms", tags=["firms"])

    def _raise_auth_http_error(exc: SupabaseAPIError) -> None:
        msg_lower = exc.message.lower()
        if exc.status_code == 409 or (
            exc.status_code == 422
            and ("already" in msg_lower or "registered" in msg_lower or "exists" in msg_lower)
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe un usuario registrado con ese correo electronico.",
            ) from exc
        if exc.status_code == 422:
            raise HTTPException(
                status_code=422,
                detail=exc.message,
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=exc.message,
        ) from exc

    def _delete_user_account_and_profile(
        supabase: SupabaseServiceClient,
        user_id: str,
    ) -> None:
        try:
            supabase.delete_auth_user(user_id)
        except SupabaseAPIError as exc:
            if exc.status_code != 404:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=exc.message,
                ) from exc
        try:
            supabase.delete_user_profile(user_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

    def _provision_user_with_profile(
        supabase: SupabaseServiceClient,
        *,
        email: str,
        password: str,
        full_name: str | None,
        role: str,
        firm_id: str | None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Create an Auth user and upsert its profile, rolling back Auth user on failure."""
        try:
            auth_user = supabase.create_auth_user(
                email=email,
                password=password,
                full_name=full_name,
                email_confirm=True,
            )
        except SupabaseAPIError as exc:
            _raise_auth_http_error(exc)

        auth_user_id = str(auth_user.get("id") or "").strip()
        if not auth_user_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Supabase no devolvio el ID del usuario creado.",
            )

        try:
            profile = supabase.upsert_user_profile(
                {
                    "id": auth_user_id,
                    "role": role,
                    "firm_id": firm_id,
                    "company_id": None,
                    "full_name": full_name,
                }
            )
        except SupabaseAPIError as exc:
            try:
                supabase.delete_auth_user(auth_user_id)
            except SupabaseAPIError:
                pass
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        return auth_user, profile

    @router.get("", response_model=list[FirmResponse])
    def list_firms(
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> list[FirmResponse]:
        """List all registered accounting firms."""
        try:
            rows = supabase.list_firms()
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc
        return [FirmResponse(**row) for row in rows]

    @router.post("", response_model=FirmResponse, status_code=status.HTTP_201_CREATED)
    def create_firm(
        payload: FirmCreate,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> FirmResponse:
        """Create a new accounting firm tenant and optional initial firm admin user."""
        admin_email = (payload.admin_email or "").strip() or None
        admin_password = (payload.admin_password or "").strip() or None
        admin_full_name = (payload.admin_full_name or "").strip() or None

        if (admin_email is None) != (admin_password is None) or (
            admin_password is not None and len(admin_password) < 6
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Para crear el admin inicial debe indicar correo y contrasena de al menos 6 caracteres.",
            )

        contact_email = (payload.contact_email or "").strip() or admin_email
        firm_data: dict[str, Any] = {
            "name": payload.name,
            "is_active": payload.is_active,
        }
        if payload.rif is not None:
            firm_data["rif"] = payload.rif
        if contact_email is not None:
            firm_data["contact_email"] = contact_email

        try:
            created = supabase.create_firm(firm_data)
        except SupabaseAPIError as exc:
            if exc.status_code == 409:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya existe una firma contable con esos datos.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if admin_email and admin_password:
            _provision_user_with_profile(
                supabase,
                email=admin_email,
                password=admin_password,
                full_name=admin_full_name,
                role="accounting_firm",
                firm_id=str(created["id"]),
            )

        return FirmResponse(**created)

    @router.get("/users", response_model=list[UserProfileResponse])
    def list_firm_users(
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> list[UserProfileResponse]:
        """List all user profiles enriched with Auth email addresses."""
        try:
            profiles = supabase.list_user_profiles()
            auth_users = supabase.list_auth_users()
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        email_by_id = {
            str(user.get("id")): user.get("email")
            for user in auth_users
            if user.get("id") is not None
        }
        return [
            UserProfileResponse(
                **{
                    **profile,
                    "email": email_by_id.get(str(profile.get("id"))),
                }
            )
            for profile in profiles
        ]

    @router.post("/users", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
    def create_firm_user(
        payload: UserProfileCreate,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> UserProfileResponse:
        """Create a new superadmin or accounting_firm Auth user and profile."""
        email = payload.email.strip()
        password = payload.password.strip()
        full_name = (payload.full_name or "").strip() or None

        if len(email) < 3 or len(password) < 6:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Debe indicar un correo valido y una contrasena de al menos 6 caracteres.",
            )

        firm_id: str | None = None
        if payload.role == "accounting_firm":
            firm_id = (payload.firm_id or "").strip() or None
            if not firm_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="El campo firm_id es obligatorio para perfiles de firma contable.",
                )
            try:
                firm = supabase.get_firm(firm_id)
            except SupabaseAPIError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=exc.message,
                ) from exc
            if firm is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Firma contable no encontrada.",
                )

        auth_user, profile = _provision_user_with_profile(
            supabase,
            email=email,
            password=password,
            full_name=full_name,
            role=payload.role,
            firm_id=firm_id,
        )
        return UserProfileResponse(**{**profile, "email": auth_user.get("email", email)})

    @router.patch("/users/{user_id}", response_model=UserProfileResponse)
    def update_firm_user(
        user_id: str,
        payload: UserProfileUpdate,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> UserProfileResponse:
        """Update an existing Auth user and user profile."""
        try:
            existing = supabase.get_user_profile(user_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Perfil de usuario no encontrado.",
            )

        target_role = payload.role if payload.role is not None else existing.get("role")
        if target_role == "accounting_firm":
            target_firm_id = (
                payload.firm_id.strip() if payload.firm_id is not None else existing.get("firm_id")
            ) or None
            if not target_firm_id:
                raise HTTPException(
                    status_code=422,
                    detail="El campo firm_id es obligatorio para perfiles de firma contable.",
                )
            try:
                firm = supabase.get_firm(str(target_firm_id))
            except SupabaseAPIError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=exc.message,
                ) from exc
            if firm is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Firma contable no encontrada.",
                )
        elif target_role == "superadmin":
            target_firm_id = None
        else:
            target_firm_id = existing.get("firm_id")

        new_email = payload.email.strip() if payload.email and payload.email.strip() else None
        new_password = (
            payload.password.strip() if payload.password and payload.password.strip() else None
        )
        if new_password is not None and len(new_password) < 6:
            raise HTTPException(
                status_code=422,
                detail="La contrasena debe tener al menos 6 caracteres.",
            )

        new_full_name = (
            payload.full_name.strip() if payload.full_name is not None else existing.get("full_name")
        )

        if new_email or new_password or payload.full_name is not None:
            try:
                supabase.update_auth_user(
                    user_id,
                    email=new_email,
                    password=new_password,
                    full_name=new_full_name,
                )
            except SupabaseAPIError as exc:
                _raise_auth_http_error(exc)

        try:
            updated = supabase.update_user_profile(
                user_id,
                {
                    "role": target_role,
                    "firm_id": target_firm_id,
                    "full_name": new_full_name,
                },
            )
            resolved_email = new_email
            if not resolved_email:
                auth_users = supabase.list_auth_users()
                resolved_email = next(
                    (u.get("email") for u in auth_users if str(u.get("id")) == str(user_id)),
                    None,
                )
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        return UserProfileResponse(**{**(updated or existing), "email": resolved_email})

    @router.delete("/users/{user_id}")
    def delete_firm_user(
        user_id: str,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> dict[str, Any]:
        """Delete an Auth user and its profile, blocking self-deletion."""
        if str(user_id) == str(current_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No puede eliminar su propia cuenta de SuperAdmin activa.",
            )

        try:
            existing = supabase.get_user_profile(user_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Perfil de usuario no encontrado.",
            )

        _delete_user_account_and_profile(supabase, user_id)
        return {"deleted": True, "id": user_id}

    @router.patch("/{firm_id}", response_model=FirmResponse)
    def update_firm(
        firm_id: str,
        payload: FirmUpdate,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> FirmResponse:
        """Update an existing accounting firm by ID."""
        try:
            updated = supabase.update_firm(firm_id, payload.model_dump(exclude_unset=True))
        except SupabaseAPIError as exc:
            if exc.status_code == 409:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Conflicto al actualizar la firma contable.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Firma contable no encontrada.",
            )
        return FirmResponse(**updated)

    @router.delete("/{firm_id}")
    def delete_firm(
        firm_id: str,
        current_user: AuthenticatedUser = Depends(require_superadmin),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> dict[str, Any]:
        """Delete an accounting firm and clean up its users, statements, and storage files."""
        try:
            existing = supabase.get_firm(firm_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Firma contable no encontrada.",
            )

        try:
            statements = supabase.list_statements_by_firm(firm_id)
            for stmt in statements:
                supabase.delete_storage_file(stmt.get("pdf_storage_path") or "")
                supabase.delete_storage_file(stmt.get("excel_storage_path") or "")
            profiles = supabase.list_user_profiles()
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        for profile in profiles:
            profile_firm_id = profile.get("firm_id")
            profile_id = str(profile.get("id") or "")
            if (
                profile_firm_id is not None
                and str(profile_firm_id) == str(firm_id)
                and profile_id
                and profile_id != str(current_user.id)
            ):
                _delete_user_account_and_profile(supabase, profile_id)

        try:
            supabase.delete_firm(firm_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        return {"deleted": True, "id": firm_id}
else:
    router = None
