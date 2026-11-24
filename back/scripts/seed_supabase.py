"""Standalone CLI script to initialize Supabase storage bucket and demo tenant records."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

BACK_DIR = Path(__file__).resolve().parents[1]
if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))

from app.core.config import get_settings
from app.core.supabase_client import (
    SupabaseAPIError,
    SupabaseServiceClient,
    get_supabase_client,
)

DEMO_FIRM_NAME = "Firma Contable Demo C.A."
DEMO_FIRM_RIF = "J-40000000-1"
DEMO_FIRM_EMAIL = "demo@cierre.local"

DEMO_COMPANY_NAME = "CYBER BROTHER 3000 C.A."
DEMO_COMPANY_RIF = "J-50360949-0"
DEMO_COMPANY_BANK = "BDV"


def _is_missing_table_error(exc: SupabaseAPIError) -> bool:
    if exc.status_code == 404:
        return True
    if isinstance(exc.payload, dict) and exc.payload.get("code") == "PGRST205":
        return True
    lowered = exc.message.lower()
    return "pgrst205" in lowered or "could not find the table" in lowered


def seed_supabase(client: SupabaseServiceClient | None = None) -> int:
    """Ensure private storage bucket exists and idempotently seed demo firm/company."""
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        print("[ERROR] SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured in .env")
        return 1

    supabase = client or get_supabase_client()
    bucket_name = settings.storage_bucket or "statements-files"

    try:
        supabase.ensure_storage_bucket(bucket_name)
        print(f"[INFO] Private storage bucket verified: {bucket_name}")
    except SupabaseAPIError as exc:
        print(f"[ERROR] Failed to verify storage bucket '{bucket_name}': HTTP {exc.status_code} - {exc.message}")
        return 1

    try:
        firms = supabase.list_firms()
    except SupabaseAPIError as exc:
        if _is_missing_table_error(exc):
            print(
                "[WARN] Table public.accounting_firms is not reachable "
                f"(HTTP {exc.status_code}: {exc.message}). "
                "Apply supabase/migrations/0001_initial_schema.sql in the Supabase SQL Editor, "
                "then re-run this script."
            )
            return 0
        print(f"[ERROR] Failed to query public.accounting_firms: HTTP {exc.status_code} - {exc.message}")
        return 1

    demo_firm: dict[str, Any] | None = next(
        (
            firm
            for firm in firms
            if firm.get("rif") == DEMO_FIRM_RIF or firm.get("name") == DEMO_FIRM_NAME
        ),
        None,
    )
    if demo_firm is None:
        demo_firm = supabase.create_firm(
            {
                "name": DEMO_FIRM_NAME,
                "rif": DEMO_FIRM_RIF,
                "contact_email": DEMO_FIRM_EMAIL,
                "is_active": True,
            }
        )
        print(f"[INFO] Created demo accounting firm: {demo_firm.get('id')} ({DEMO_FIRM_NAME})")
    else:
        print(f"[INFO] Demo accounting firm already exists: {demo_firm.get('id')} ({DEMO_FIRM_NAME})")

    firm_id = str(demo_firm.get("id") or "").strip()
    if not firm_id:
        print("[ERROR] Demo firm response did not include an id")
        return 1

    companies = supabase.list_companies(firm_id=firm_id)
    demo_company: dict[str, Any] | None = next(
        (
            company
            for company in companies
            if company.get("rif") == DEMO_COMPANY_RIF
            or company.get("business_name") == DEMO_COMPANY_NAME
        ),
        None,
    )
    if demo_company is None:
        demo_company = supabase.create_company(
            {
                "firm_id": firm_id,
                "business_name": DEMO_COMPANY_NAME,
                "rif": DEMO_COMPANY_RIF,
                "default_bank": DEMO_COMPANY_BANK,
                "is_active": True,
            }
        )
        print(f"[INFO] Created demo client company: {demo_company.get('id')} ({DEMO_COMPANY_NAME})")
    else:
        print(f"[INFO] Demo client company already exists: {demo_company.get('id')} ({DEMO_COMPANY_NAME})")

    return 0


def main() -> int:
    return seed_supabase()


if __name__ == "__main__":
    raise SystemExit(main())
