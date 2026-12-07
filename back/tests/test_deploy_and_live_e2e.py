"""Deployment CORS configuration tests and live Supabase multi-bank E2E tests."""

from __future__ import annotations

import io
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import jwt
import openpyxl
import pytest
from starlette.formparsers import MultiPartParser

MultiPartParser.spool_max_size = 50 * 1024 * 1024

BACK_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACK_DIR.parent
SAMPLES_DIR = REPO_ROOT / "samples"
BDV_PDF = SAMPLES_DIR / "estado-de-cuenta-BDV.pdf"
BDT_PDF = SAMPLES_DIR / "estado-de-cuenta-BDT.pdf"

if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))


def test_parse_cors_origins_strips_trailing_slashes_and_whitespace() -> None:
    from app.core.config import DEFAULT_CORS_ORIGINS, parse_cors_origins

    parsed = parse_cors_origins(" https://cierre-front.vercel.app/ , http://localhost:5173/ , ")
    assert parsed == ["https://cierre-front.vercel.app", "http://localhost:5173"]

    expected_default = [item.strip().rstrip("/") for item in DEFAULT_CORS_ORIGINS.split(",") if item.strip()]
    assert parse_cors_origins("") == expected_default
    assert parse_cors_origins(None) == expected_default


def test_cors_preflight_matches_origin_when_env_has_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.main import create_app

    monkeypatch.setenv("CORS_ORIGINS", "https://cierre-front.vercel.app/")
    app = create_app()
    assert app is not None

    with _make_asgi_client(app) as client:
        response = client.options(
            "/api/health",
            headers={
                "Origin": "https://cierre-front.vercel.app",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "https://cierre-front.vercel.app"


def _make_asgi_client(app: Any) -> httpx.Client:
    """Create a synchronous httpx.Client over ASGI without spawning an OS socketpair."""

    class _SyncAsgiTransport(httpx.BaseTransport):
        def __init__(self, asgi_app: Any) -> None:
            self.asgi_app = asgi_app

        def handle_request(self, request: httpx.Request) -> httpx.Response:
            import anyio.to_thread

            body = request.read()
            raw_path = request.url.raw_path
            path_bytes, _, query_bytes = raw_path.partition(b"?")
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": request.method,
                "scheme": request.url.scheme or "http",
                "path": request.url.path,
                "raw_path": path_bytes,
                "query_string": query_bytes,
                "headers": [(k.lower(), v) for k, v in request.headers.raw],
                "server": (request.url.host or "testserver", request.url.port or 80),
                "client": ("testclient", 50000),
            }

            async def _invoke() -> tuple[int, list[tuple[bytes, bytes]], bytes]:
                response_status = 500
                response_headers: list[tuple[bytes, bytes]] = []
                body_chunks: list[bytes] = []
                body_sent = False

                async def receive() -> dict[str, Any]:
                    nonlocal body_sent
                    if not body_sent:
                        body_sent = True
                        return {"type": "http.request", "body": body, "more_body": False}
                    return {"type": "http.disconnect"}

                async def send(message: dict[str, Any]) -> None:
                    nonlocal response_status, response_headers
                    msg_type = message.get("type")
                    if msg_type == "http.response.start":
                        response_status = int(message["status"])
                        response_headers = list(message.get("headers", []))
                    elif msg_type == "http.response.body":
                        chunk = message.get("body", b"")
                        if chunk:
                            body_chunks.append(chunk)

                await self.asgi_app(scope, receive, send)
                return response_status, response_headers, b"".join(body_chunks)

            async def _inline_run_sync(
                func: Callable[..., Any], *args: Any, **kwargs: Any
            ) -> Any:
                return func(*args)

            original_run_sync = anyio.to_thread.run_sync
            anyio.to_thread.run_sync = _inline_run_sync  # type: ignore[assignment]
            coro = _invoke()
            try:
                coro.send(None)
            except StopIteration as stop:
                status_code, raw_headers, response_body = stop.value
            else:
                coro.close()
                raise RuntimeError("ASGI coroutine yielded unexpectedly in sync test transport.")
            finally:
                anyio.to_thread.run_sync = original_run_sync

            return httpx.Response(
                status_code=status_code,
                headers=raw_headers,
                content=response_body,
                request=request,
            )

    return httpx.Client(transport=_SyncAsgiTransport(app), base_url="http://testserver")


def _obtain_superadmin_bearer_token() -> str:
    """Return a valid superadmin JWT for live Supabase API calls."""
    from app.core.config import get_settings
    from app.core.supabase_client import get_supabase_client
    from scripts.seed_supabase import SUPERADMIN_EMAIL, SUPERADMIN_PASSWORD

    settings = get_settings()
    supabase = get_supabase_client()

    if settings.supabase_jwt_secret:
        users = supabase.list_auth_users()
        admin_user = next(
            (u for u in users if str(u.get("email") or "").strip().lower() == SUPERADMIN_EMAIL.lower()),
            None,
        )
        if admin_user is not None:
            return jwt.encode(
                {
                    "sub": str(admin_user["id"]),
                    "email": SUPERADMIN_EMAIL,
                    "aud": "authenticated",
                    "role": "authenticated",
                },
                settings.supabase_jwt_secret,
                algorithm="HS256",
            )

    auth_response = httpx.post(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": settings.supabase_anon_key},
        json={"email": SUPERADMIN_EMAIL, "password": SUPERADMIN_PASSWORD},
        timeout=30.0,
    )
    assert auth_response.status_code == 200, f"Supabase auth login failed: {auth_response.text}"
    access_token = auth_response.json().get("access_token")
    assert access_token, "Supabase auth login did not return an access_token"
    return str(access_token)


def _delete_statement_and_files(service: Any, statement: dict[str, Any]) -> None:
    pdf_path = str(statement.get("pdf_storage_path") or "")
    excel_path = str(statement.get("excel_storage_path") or "")
    if pdf_path:
        service.delete_storage_file(pdf_path)
    if excel_path:
        service.delete_storage_file(excel_path)
    service.delete_statement(str(statement["id"]))


def test_live_supabase_cleanup_and_multibank_e2e() -> None:
    if os.getenv("RUN_LIVE_SUPABASE_E2E") != "1":
        pytest.skip("Set RUN_LIVE_SUPABASE_E2E=1 to run live Supabase E2E test")

    from app.core.config import get_settings
    from app.core.supabase_client import get_supabase_client
    from app.main import create_app
    from scripts.seed_supabase import (
        DEMO_COMPANY_NAME,
        DEMO_COMPANY_RIF,
        seed_supabase,
    )

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        pytest.skip("Supabase live credentials are not configured in .env")

    assert BDV_PDF.is_file(), f"Missing sample BDV PDF: {BDV_PDF}"
    assert BDT_PDF.is_file(), f"Missing sample BDT PDF: {BDT_PDF}"

    service = get_supabase_client()

    # Step A: Legacy cleanup for any Cyber company and its statements/storage files
    all_companies = service.list_companies(firm_id=None)
    cyber_companies = [
        company
        for company in all_companies
        if (company.get("business_name") or "").strip() == "CYBER BROTHER 3000 C.A."
        or "cyber" in (company.get("business_name") or "").lower()
    ]
    for legacy_company in cyber_companies:
        legacy_id = str(legacy_company["id"])
        for stmt in service.list_statements(company_id=legacy_id, firm_id=None):
            _delete_statement_and_files(service, stmt)
        service.delete_company(legacy_id)

    remaining_companies = service.list_companies(firm_id=None)
    assert not any("cyber" in (c.get("business_name") or "").lower() for c in remaining_companies)

    # Step B: Ensure COMERCIALIZADORA LOS ANDES, C.A. (J-50360949-0) exists and start clean
    target_company = next(
        (
            c
            for c in remaining_companies
            if c.get("rif") == DEMO_COMPANY_RIF or c.get("business_name") == DEMO_COMPANY_NAME
        ),
        None,
    )
    if target_company is None:
        assert seed_supabase(service) == 0
        remaining_companies = service.list_companies(firm_id=None)
        target_company = next(
            (
                c
                for c in remaining_companies
                if c.get("rif") == DEMO_COMPANY_RIF or c.get("business_name") == DEMO_COMPANY_NAME
            ),
            None,
        )
    assert target_company is not None, "Target demo company was not found or seeded"
    company_id = str(target_company["id"])

    for existing_stmt in service.list_statements(company_id=company_id, firm_id=None):
        _delete_statement_and_files(service, existing_stmt)

    token = _obtain_superadmin_bearer_token()
    headers = {"Authorization": f"Bearer {token}"}

    app = create_app()
    assert app is not None

    with _make_asgi_client(app) as client:
        with BDV_PDF.open("rb") as f_bdv:
            bdv_upload = client.post(
                "/api/statements/process",
                headers=headers,
                data={"company_id": company_id, "period_label": "OCTUBRE 2026"},
                files={"file": (BDV_PDF.name, f_bdv, "application/pdf")},
            )
        assert bdv_upload.status_code == 200, bdv_upload.text

        with BDT_PDF.open("rb") as f_bdt:
            bdt_upload = client.post(
                "/api/statements/process",
                headers=headers,
                data={"company_id": company_id, "period_label": "OCTUBRE 2026"},
                files={"file": (BDT_PDF.name, f_bdt, "application/pdf")},
            )
        assert bdt_upload.status_code == 200, bdt_upload.text

        listed = client.get(
            "/api/statements",
            params={"company_id": company_id},
            headers=headers,
        )
        assert listed.status_code == 200, listed.text
        rows = listed.json()
        assert len(rows) == 2

        by_bank = {row["bank_code"]: row for row in rows}
        assert set(by_bank.keys()) == {"BDV", "BDT"}

        bdv_row = by_bank["BDV"]
        assert bdv_row["bank_code"] == "BDV"
        assert bdv_row["sudeban_code"] == "0102"
        assert bdv_row["transactions_count"] == 603

        bdt_row = by_bank["BDT"]
        assert bdt_row["bank_code"] == "BDT"
        assert bdt_row["sudeban_code"] == "0175"
        assert bdt_row["account_number"] == "0175-****-**-*****4041"
        assert bdt_row["transactions_count"] == 230
        assert bdt_row["totals_summary"]["credits_count"] == 76
        assert bdt_row["totals_summary"]["debits_count"] == 154

        # Step C: Storage downloads & Excel formula check
        downloaded_bytes: dict[tuple[str, str], bytes] = {}
        for bank_code, stmt_id in (("BDV", bdv_row["id"]), ("BDT", bdt_row["id"])):
            for file_type in ("xlsx", "pdf"):
                dl_meta = client.get(
                    f"/api/statements/{stmt_id}/download",
                    params={"file_type": file_type},
                    headers=headers,
                )
                assert dl_meta.status_code == 200, dl_meta.text
                signed_url = dl_meta.json()["signed_url"]
                assert signed_url
                file_resp = httpx.get(signed_url, timeout=30.0)
                assert file_resp.status_code == 200, f"Download failed for {bank_code} {file_type}"
                assert len(file_resp.content) > 0
                if file_type == "pdf":
                    assert file_resp.content.startswith(b"%PDF")
                downloaded_bytes[(bank_code, file_type)] = file_resp.content

        wb = openpyxl.load_workbook(io.BytesIO(downloaded_bytes[("BDV", "xlsx")]), data_only=False)
        assert "1_Movimientos_Diarios_BDV" in wb.sheetnames
        assert "2_Cuadro_Abuela_BDV" in wb.sheetnames

        ws2 = wb["2_Cuadro_Abuela_BDV"]
        a8_val = str(ws2["A8"].value or "")
        assert a8_val.startswith("=IF(COUNT(")

        for row_num in range(9, 39):
            formula = str(ws2[f"A{row_num}"].value or "")
            assert "SMALL(" in formula
            assert "COUNTIF(" in formula
            assert "@" not in formula

        for col_letter in ("B", "C", "D", "E", "F", "G", "H"):
            summary_formula = str(ws2[f"{col_letter}8"].value or "")
            assert "SUMIFS(" in summary_formula
            assert "'1_Movimientos_Diarios_BDV'" in summary_formula
