"""FastAPI router for multi-tenant client companies management."""

from __future__ import annotations

try:
    from fastapi import APIRouter, Depends, HTTPException, Query, status

    FASTAPI_AVAILABLE = True
except ImportError:
    APIRouter = None  # type: ignore[assignment]
    Depends = None  # type: ignore[assignment]
    HTTPException = RuntimeError  # type: ignore[assignment,misc]
    Query = None  # type: ignore[assignment]
    status = None  # type: ignore[assignment]
    FASTAPI_AVAILABLE = False

if FASTAPI_AVAILABLE:
    from app.core.auth import AuthenticatedUser, require_accounting_firm
    from app.core.supabase_client import (
        SupabaseAPIError,
        SupabaseServiceClient,
        get_supabase_client,
    )
    from app.schemas.statement import CompanyCreate, CompanyResponse, CompanyUpdate

    router = APIRouter(prefix="/api/companies", tags=["companies"])

    @router.get("", response_model=list[CompanyResponse])
    def list_companies(
        firm_id: str | None = Query(default=None),
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> list[CompanyResponse]:
        """List client companies scoped to the authenticated accounting firm."""
        if current_user.role == "accounting_firm":
            if firm_id is not None and str(firm_id) != str(current_user.firm_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="No autorizado para consultar otra firma.",
                )
            effective_firm_id = current_user.firm_id
        else:
            effective_firm_id = firm_id

        try:
            rows = supabase.list_companies(firm_id=effective_firm_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc
        return [CompanyResponse(**row) for row in rows]

    @router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
    def create_company(
        payload: CompanyCreate,
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> CompanyResponse:
        """Create a client company bound to the caller's firm tenant."""
        if current_user.role == "accounting_firm":
            target_firm_id = current_user.firm_id
        else:
            target_firm_id = payload.firm_id
            if not target_firm_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El campo firm_id es requerido para superadmin.",
                )

        data = payload.model_dump(exclude_none=True)
        data["firm_id"] = target_firm_id

        try:
            created = supabase.create_company(data)
        except SupabaseAPIError as exc:
            if exc.status_code == 409:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya existe una empresa con ese RIF en la firma.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc
        return CompanyResponse(**created)

    @router.patch("/{company_id}", response_model=CompanyResponse)
    def update_company(
        company_id: str,
        payload: CompanyUpdate,
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> CompanyResponse:
        """Update a client company after verifying tenant ownership."""
        try:
            existing = supabase.get_company(company_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa no encontrada.",
            )

        if current_user.role == "accounting_firm" and str(existing.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acceso denegado a empresa de otra firma contable.",
            )

        try:
            updated = supabase.update_company(company_id, payload.model_dump(exclude_unset=True))
        except SupabaseAPIError as exc:
            if exc.status_code == 409:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya existe una empresa con ese RIF en la firma.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        return CompanyResponse(**(updated or existing))

    @router.delete("/{company_id}")
    def delete_company(
        company_id: str,
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> dict[str, object]:
        """Delete a client company and clean up stored statement files after tenant check."""
        try:
            existing = supabase.get_company(company_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa no encontrada.",
            )

        if current_user.role == "accounting_firm" and str(existing.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tiene permisos sobre esta empresa cliente.",
            )

        try:
            statements = supabase.list_statements(company_id=company_id)
            for stmt in statements:
                supabase.delete_storage_file(stmt.get("pdf_storage_path") or "")
                supabase.delete_storage_file(stmt.get("excel_storage_path") or "")
            supabase.delete_company(company_id)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.message,
            ) from exc

        return {"deleted": True, "id": company_id}
else:
    router = None
