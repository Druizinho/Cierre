"""FastAPI router for superadmin management of accounting firms."""

from __future__ import annotations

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
    from app.schemas.statement import FirmCreate, FirmResponse, FirmUpdate

    router = APIRouter(prefix="/api/firms", tags=["firms"])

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
        """Create a new accounting firm tenant."""
        try:
            created = supabase.create_firm(payload.model_dump(exclude_none=True))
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
        return FirmResponse(**created)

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
else:
    router = None
