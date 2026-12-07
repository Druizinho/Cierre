"""FastAPI router for bank statement PDF parsing, Excel export, and SaaS persistence."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from app.exporters.excel_exporter import export_statement_to_excel
from app.parsers import parse_statement_pdf
from app.parsers.base import SUDEBAN_REGISTRY
from app.schemas.statement import (
    GeneratedStatementResponse,
    ParsedStatement,
    StatementDownloadResponse,
)

try:
    from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
    from fastapi.responses import Response

    FASTAPI_AVAILABLE = True
except ImportError:
    APIRouter = None  # type: ignore[assignment]
    Depends = None  # type: ignore[assignment]
    File = None  # type: ignore[assignment]
    Form = None  # type: ignore[assignment]
    HTTPException = RuntimeError  # type: ignore[assignment,misc]
    Query = None  # type: ignore[assignment]
    UploadFile = Any  # type: ignore[assignment,misc]
    Response = Any  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False

XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


_BANK_NAMES: dict[str, str] = {
    code: name for _sudeban, (code, name) in SUDEBAN_REGISTRY.items()
}
_SUDEBAN_CODES: dict[str, str] = {
    code: sudeban for sudeban, (code, _name) in SUDEBAN_REGISTRY.items()
}


def _hydrate_statement_row(row: dict[str, Any]) -> dict[str, Any]:
    """Fill bank_name, sudeban_code and account_number from totals_summary or bank maps."""
    totals_raw = row.get("totals_summary") if isinstance(row.get("totals_summary"), dict) else {}
    bank_code = str(row.get("bank_code") or "").upper()
    hydrated = dict(row)
    hydrated["bank_name"] = (
        row.get("bank_name") or totals_raw.get("bank_name") or _BANK_NAMES.get(bank_code) or bank_code
    )
    hydrated["sudeban_code"] = (
        row.get("sudeban_code") or totals_raw.get("sudeban_code") or _SUDEBAN_CODES.get(bank_code)
    )
    hydrated["account_number"] = row.get("account_number") or totals_raw.get("account_number")
    return hydrated


def _safe_filename(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_")
    return cleaned or "estado_de_cuenta"


def _build_export_filename(statement: ParsedStatement) -> str:
    bank = _safe_filename(statement.bank_code or "BANCO")
    period = _safe_filename(statement.period_label or "PERIODO")
    return f"ESTADO_DE_CUENTA_{bank}_{period}.xlsx"


def parse_uploaded_pdf_bytes(
    pdf_bytes: bytes,
    filename: str = "statement.pdf",
    bank_code: str | None = None,
) -> ParsedStatement:
    """Persist PDF bytes to a temporary file, parse it, and remove the temp file."""
    suffix = Path(filename).suffix.lower() or ".pdf"
    if suffix != ".pdf":
        raise ValueError("Only PDF files are supported.")
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = Path(tmp.name)
        if bank_code:
            return parse_statement_pdf(tmp_path, bank_code=bank_code)
        return parse_statement_pdf(tmp_path)
    finally:
        if tmp_path is not None and tmp_path.exists():
            os.unlink(tmp_path)


if FASTAPI_AVAILABLE:
    from app.core.auth import (
        AuthenticatedUser,
        require_accounting_firm,
    )
    from app.core.config import get_settings
    from app.core.supabase_client import (
        SupabaseAPIError,
        SupabaseServiceClient,
        get_supabase_client,
    )

    router = APIRouter(prefix="/api/statements", tags=["statements"])

    @router.post("/parse", response_model=ParsedStatement)
    async def parse_statement_endpoint(
        file: UploadFile = File(...),
        bank_code: str | None = Form(default=None),
    ) -> ParsedStatement:
        """Parse an uploaded bank statement PDF into normalized JSON."""
        filename = file.filename or "statement.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are supported.")
        pdf_bytes = await file.read()
        try:
            return parse_uploaded_pdf_bytes(pdf_bytes, filename=filename, bank_code=bank_code)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Failed to parse PDF: {exc}") from exc

    @router.post("/export-excel")
    async def export_excel_endpoint(statement: ParsedStatement) -> Response:
        """Generate a 3-sheet Excel workbook from a ParsedStatement payload."""
        xlsx_bytes = export_statement_to_excel(statement)
        out_name = _build_export_filename(statement)
        return Response(
            content=xlsx_bytes,
            media_type=XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{out_name}"'},
        )

    @router.post("/process", response_model=GeneratedStatementResponse)
    async def process_statement(
        company_id: str = Form(..., description="UUID de la empresa cliente."),
        period_label: str = Form(..., description="Etiqueta del periodo, ej. OCTUBRE 2026."),
        file: UploadFile = File(..., description="Estado de cuenta bancario en PDF."),
        bank_code: str | None = Form(default=None, description="Codigo opcional del banco (BDV, BDT o BANCAMIGA)."),
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> GeneratedStatementResponse:
        """Parse an uploaded PDF in memory, generate Excel, store files, and record summary."""
        try:
            company = supabase.get_company(company_id)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        if company is None:
            raise HTTPException(status_code=404, detail="Empresa cliente no encontrada.")

        if current_user.role == "accounting_firm" and str(company.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(status_code=403, detail="No tiene permisos sobre esta empresa cliente.")

        if not company.get("is_active", True):
            raise HTTPException(status_code=403, detail="La empresa cliente se encuentra inactiva.")

        filename = file.filename or "statement.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are supported.")
        pdf_bytes = await file.read()
        if not pdf_bytes:
            raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

        try:
            statement = parse_uploaded_pdf_bytes(pdf_bytes, filename=filename, bank_code=bank_code)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Failed to parse PDF: {exc}") from exc

        clean_period = period_label.strip() or statement.period_label or "PERIODO"
        statement.period_label = clean_period
        if not statement.company_name:
            statement.company_name = str(company.get("business_name") or "")
        if not statement.rif:
            statement.rif = str(company.get("rif") or "")

        xlsx_bytes = export_statement_to_excel(statement)

        firm_id_str = str(company.get("firm_id"))
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        period_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", clean_period.upper()).strip("_") or "PERIODO"
        rif_slug = re.sub(r"[^A-Za-z0-9_-]+", "", (statement.rif or company.get("rif") or "SINRIF").upper())
        bank_slug = re.sub(r"[^A-Za-z0-9_-]+", "", (statement.bank_code or "BANCO").upper())
        folder = f"{firm_id_str}/{company_id}/{timestamp}_{period_slug}"
        pdf_storage_path = f"{folder}/original.pdf"
        excel_storage_path = f"{folder}/ESTADO_DE_CUENTA_{rif_slug}_{bank_slug}_{period_slug}.xlsx"

        try:
            supabase.ensure_storage_bucket()
        except Exception:
            pass

        try:
            supabase.upload_file(pdf_storage_path, pdf_bytes, content_type="application/pdf")
            supabase.upload_file(excel_storage_path, xlsx_bytes, content_type=XLSX_MEDIA_TYPE)
        except SupabaseAPIError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Error al subir archivos a Supabase Storage: {exc.message}",
            ) from exc

        alerts_list = statement.alerts
        totals_payload = statement.totals.model_dump(mode="json")
        totals_payload["bank_name"] = statement.bank_name
        totals_payload["account_number"] = statement.account_number
        totals_payload["sudeban_code"] = statement.sudeban_code
        record_payload = {
            "firm_id": firm_id_str,
            "company_id": company_id,
            "bank_code": statement.bank_code,
            "sudeban_code": statement.sudeban_code,
            "period_label": clean_period,
            "original_pdf_filename": filename,
            "pdf_storage_path": pdf_storage_path,
            "excel_storage_path": excel_storage_path,
            "transactions_count": len(statement.transactions),
            "unclassified_rows_count": len(alerts_list),
            "unclassified_rows_detail": [item.model_dump(mode="json") for item in alerts_list],
            "totals_summary": totals_payload,
            "created_by": current_user.id,
        }

        try:
            inserted = supabase.insert_statement(record_payload)
            excel_url = supabase.create_signed_url(excel_storage_path)
            pdf_url = supabase.create_signed_url(pdf_storage_path)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        hydrated = _hydrate_statement_row(inserted)
        hydrated["bank_name"] = inserted.get("bank_name") or statement.bank_name or hydrated["bank_name"]
        hydrated["account_number"] = hydrated.get("account_number") or statement.account_number or None
        response_data = {
            **hydrated,
            "excel_download_url": excel_url,
            "pdf_download_url": pdf_url,
        }
        return GeneratedStatementResponse(**response_data)

    @router.get("", response_model=list[GeneratedStatementResponse])
    def list_statements(
        company_id: str = Query(..., description="UUID de la empresa cliente."),
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> list[GeneratedStatementResponse]:
        """List generated statements for a company after verifying tenant access."""
        try:
            company = supabase.get_company(company_id)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        if company is None:
            raise HTTPException(status_code=404, detail="Empresa cliente no encontrada.")

        if current_user.role == "accounting_firm" and str(company.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(status_code=403, detail="No tiene permisos sobre esta empresa cliente.")

        firm_scope = current_user.firm_id if current_user.role == "accounting_firm" else None
        try:
            rows = supabase.list_statements(company_id=company_id, firm_id=firm_scope)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        return [GeneratedStatementResponse(**_hydrate_statement_row(row)) for row in rows]

    @router.get("/{statement_id}/download", response_model=StatementDownloadResponse)
    def download_statement(
        statement_id: str,
        file_type: Literal["xlsx", "pdf"] = Query(default="xlsx"),
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> StatementDownloadResponse:
        """Generate a signed download URL for a stored Excel or PDF statement file."""
        try:
            stmt = supabase.get_statement(statement_id)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        if stmt is None:
            raise HTTPException(status_code=404, detail="Estado de cuenta no encontrado.")

        if current_user.role == "accounting_firm" and str(stmt.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(status_code=403, detail="Acceso denegado a estado de cuenta de otra firma.")

        storage_path = stmt["excel_storage_path"] if file_type == "xlsx" else stmt["pdf_storage_path"]
        filename = (
            storage_path.rsplit("/", 1)[-1]
            if file_type == "xlsx"
            else (stmt.get("original_pdf_filename") or "original.pdf")
        )

        try:
            signed_url = supabase.create_signed_url(storage_path)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        return StatementDownloadResponse(
            statement_id=str(stmt["id"]),
            file_type=file_type,
            filename=filename,
            storage_path=storage_path,
            signed_url=signed_url,
            expires_in=get_settings().signed_url_expires_in,
        )

    @router.delete("/{statement_id}")
    def delete_statement(
        statement_id: str,
        current_user: AuthenticatedUser = Depends(require_accounting_firm),
        supabase: SupabaseServiceClient = Depends(get_supabase_client),
    ) -> dict[str, Any]:
        """Delete a generated statement record and its PDF/Excel storage files."""
        try:
            statement = supabase.get_statement(statement_id)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        if statement is None:
            raise HTTPException(status_code=404, detail="Estado de cuenta no encontrado.")

        if current_user.role == "accounting_firm" and str(statement.get("firm_id")) != str(current_user.firm_id):
            raise HTTPException(
                status_code=403,
                detail="No tiene permisos sobre este estado de cuenta.",
            )

        try:
            supabase.delete_storage_file(statement.get("pdf_storage_path") or "")
            supabase.delete_storage_file(statement.get("excel_storage_path") or "")
            supabase.delete_statement(statement_id)
        except SupabaseAPIError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc

        return {"deleted": True, "id": statement_id}
else:
    router = None
