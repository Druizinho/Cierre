from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

CategoryCode = Literal[
    "LIQ_POS",
    "PAGO_MOVIL",
    "ABONO_INT",
    "OTROS_CREDITOS",
    "COMISION_PM_OTROS",
    "COMISION_PM_BDV",
    "COMISION_TRANSF",
    "COMISION_POS",
    "COMISION_OTRA",
    "MTO_CTA",
    "IGTF_IMPUESTO",
    "RET_ISLR",
    "OTROS_EGRESOS",
]

ALL_CATEGORY_CODES: tuple[str, ...] = (
    "LIQ_POS",
    "PAGO_MOVIL",
    "ABONO_INT",
    "OTROS_CREDITOS",
    "COMISION_PM_OTROS",
    "COMISION_PM_BDV",
    "COMISION_TRANSF",
    "COMISION_POS",
    "COMISION_OTRA",
    "MTO_CTA",
    "IGTF_IMPUESTO",
    "RET_ISLR",
    "OTROS_EGRESOS",
)


class NormalizedTransaction(BaseModel):
    row_index: int = Field(..., description="1-based movement index (Excel row = 7 + row_index)")
    excel_row: int = Field(..., description="Exact row number in 1_Movimientos_Diarios_BDV (starts at 8)")
    tx_date: date
    reference: str = ""
    description: str
    movement_type: Literal["ND", "NC"]
    debit: float = Field(0.0, ge=0.0)
    credit: float = Field(0.0, ge=0.0)
    category_code: CategoryCode
    needs_review: bool = False
    review_reason: str | None = None


class ReviewAlertItem(BaseModel):
    excel_row: int
    tx_date: date
    reference: str
    description: str
    movement_type: Literal["ND", "NC"]
    amount: float
    assigned_category: CategoryCode
    review_reason: str


class StatementTotalsSummary(BaseModel):
    total_credits: float = 0.0
    total_debits: float = 0.0
    credits_count: int = 0
    debits_count: int = 0
    by_category: dict[str, float] = Field(default_factory=dict)
    comision_pm_otros: float = 0.0
    comision_pm_bdv: float = 0.0
    comision_transf: float = 0.0
    comision_pos: float = 0.0
    comision_otra: float = 0.0
    subtotal_comisiones_bancarias: float = 0.0
    mto_cta: float = 0.0
    igtf_impuesto: float = 0.0
    ret_islr: float = 0.0
    otros_egresos: float = 0.0
    total_columna_h: float = 0.0
    total_gastos_deducibles: float = 0.0
    total_cargos_bancarios_fiscales: float = 0.0


class ParsedStatement(BaseModel):
    bank_code: str
    bank_name: str
    sudeban_code: str
    company_name: str
    rif: str = ""
    account_number: str = ""
    period_label: str = ""
    reported_total_debits: float | None = None
    reported_total_credits: float | None = None
    reported_transactions_count: int | None = None
    transactions: list[NormalizedTransaction] = Field(default_factory=list)
    alerts: list[ReviewAlertItem] = Field(default_factory=list)
    totals: StatementTotalsSummary = Field(default_factory=StatementTotalsSummary)


class FirmCreate(BaseModel):
    name: str = Field(..., min_length=1)
    rif: str | None = None
    contact_email: str | None = None
    is_active: bool = True
    admin_full_name: str | None = None
    admin_email: str | None = None
    admin_password: str | None = None


class UserProfileCreate(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)
    full_name: str | None = None
    role: Literal["superadmin", "accounting_firm"] = "accounting_firm"
    firm_id: str | None = None


class UserProfileUpdate(BaseModel):
    email: str | None = None
    password: str | None = None
    full_name: str | None = None
    role: Literal["superadmin", "accounting_firm"] | None = None
    firm_id: str | None = None


class UserProfileResponse(BaseModel):
    id: str
    email: str | None = None
    full_name: str | None = None
    role: str
    firm_id: str | None = None
    company_id: str | None = None
    created_at: str | None = None


class FirmUpdate(BaseModel):
    name: str | None = None
    rif: str | None = None
    contact_email: str | None = None
    is_active: bool | None = None


class FirmResponse(BaseModel):
    id: str
    name: str
    rif: str | None = None
    contact_email: str | None = None
    is_active: bool = True
    created_at: str | None = None


class CompanyCreate(BaseModel):
    business_name: str = Field(..., min_length=1)
    rif: str = Field(..., min_length=1)
    default_bank: str = Field(default="BDV", min_length=2)
    account_mask: str | None = None
    is_active: bool = True
    firm_id: str | None = None


class CompanyUpdate(BaseModel):
    business_name: str | None = None
    rif: str | None = None
    default_bank: str | None = None
    account_mask: str | None = None
    is_active: bool | None = None


class CompanyResponse(BaseModel):
    id: str
    firm_id: str
    business_name: str
    rif: str
    default_bank: str = "BDV"
    account_mask: str | None = None
    is_active: bool = True
    created_at: str | None = None


class GeneratedStatementResponse(BaseModel):
    id: str
    firm_id: str
    company_id: str
    bank_code: str
    bank_name: str | None = None
    sudeban_code: str | None = None
    account_number: str | None = None
    period_label: str
    original_pdf_filename: str
    pdf_storage_path: str
    excel_storage_path: str
    transactions_count: int = 0
    unclassified_rows_count: int = 0
    unclassified_rows_detail: list[ReviewAlertItem] = Field(default_factory=list)
    totals_summary: StatementTotalsSummary = Field(default_factory=StatementTotalsSummary)
    created_by: str | None = None
    created_at: str | None = None
    excel_download_url: str | None = None
    pdf_download_url: str | None = None


class StatementDownloadResponse(BaseModel):
    statement_id: str
    file_type: Literal["xlsx", "pdf"]
    filename: str
    storage_path: str
    signed_url: str
    expires_in: int = 3600
