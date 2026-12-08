from abc import ABC, abstractmethod
from io import BytesIO
from pathlib import Path
import re
from typing import Union

import pdfplumber

from app.schemas.statement import (
    ALL_CATEGORY_CODES,
    NormalizedTransaction,
    ParsedStatement,
    ReviewAlertItem,
    StatementTotalsSummary,
)

PdfSource = Union[bytes, bytearray, str, Path]

SUDEBAN_REGISTRY: dict[str, tuple[str, str]] = {
    "0102": ("BDV", "Banco de Venezuela"),
    "0175": ("BDT", "Banco Digital de los Trabajadores"),
    "0134": ("BANESCO", "Banesco"),
    "0105": ("MERCANTIL", "Banco Mercantil"),
    "0108": ("PROVINCIAL", "BBVA Provincial"),
    "0172": ("BANCAMIGA", "Bancamiga"),
    "0191": ("BNC", "Banco Nacional de Credito"),
}

_SPANISH_MONTHS: dict[int, str] = {
    1: "ENERO",
    2: "FEBRERO",
    3: "MARZO",
    4: "ABRIL",
    5: "MAYO",
    6: "JUNIO",
    7: "JULIO",
    8: "AGOSTO",
    9: "SEPTIEMBRE",
    10: "OCTUBRE",
    11: "NOVIEMBRE",
    12: "DICIEMBRE",
}

_ACCOUNT_PREFIX_RE = re.compile(
    r"(?:c[oó]digo\s+cuenta|nro\.?\s*cuenta|cuenta(?:\s+bancaria)?|account)\s*:?\s*"
    r"(0102|0175|0134|0105|0108|0172|0191)[\d\-\*\s]{4,}",
    re.IGNORECASE,
)

_FULL_ACCOUNT_RE = re.compile(
    r"\b(0102|0175|0134|0105|0108|0172|0191)(?:-\*{4}-\*\*-\*{5}\d{4}|\*{4,}\d{4}|\d{16})\b"
)

_KEYWORD_SUDEBAN: tuple[tuple[str, str], ...] = (
    ("bdvenlinea", "0102"),
    ("banco de venezuela", "0102"),
    ("g-20009997-6", "0102"),
    ("banco digital de los trabajadores", "0175"),
    ("atencion bdt", "0175"),
    ("atención bdt", "0175"),
    ("bicentenario", "0175"),
    ("banesco", "0134"),
    ("mercantil", "0105"),
    ("provincial", "0108"),
    ("bancamiga", "0172"),
    ("tubanca", "0172"),
    ("banco nacional de credito", "0191"),
    ("banco nacional de crédito", "0191"),
)


def parse_venezuelan_amount(raw: str) -> float:
    """Parse Venezuelan formatted numeric string (e.g. '52.114,23' or '-524.604,09') to float."""
    cleaned = raw.strip().replace(" ", "")
    if not cleaned:
        raise ValueError("Empty amount string")
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    return float(cleaned)


def detect_bank_from_text(text: str) -> tuple[str, str, str]:
    """Return (bank_code, bank_name, sudeban_code) detected from PDF text."""
    for pattern in (_ACCOUNT_PREFIX_RE, _FULL_ACCOUNT_RE):
        match = pattern.search(text)
        if match:
            sudeban = match.group(1)
            bank_code, bank_name = SUDEBAN_REGISTRY[sudeban]
            return bank_code, bank_name, sudeban

    lowered = text.lower()
    for keyword, sudeban in _KEYWORD_SUDEBAN:
        if keyword in lowered:
            bank_code, bank_name = SUDEBAN_REGISTRY[sudeban]
            return bank_code, bank_name, sudeban

    raise ValueError("No se pudo detectar el banco emisor del estado de cuenta PDF.")


def infer_period_label(transactions: list[NormalizedTransaction]) -> str:
    """Build a period label like 'OCTUBRE 2026' from the first parsed transaction date."""
    if not transactions:
        return ""
    first_date = transactions[0].tx_date
    month_name = _SPANISH_MONTHS.get(first_date.month, f"{first_date.month:02d}")
    return f"{month_name} {first_date.year}"


def compute_statement_totals(
    transactions: list[NormalizedTransaction],
) -> tuple[StatementTotalsSummary, list[ReviewAlertItem]]:
    """Compute statement totals, 11-row Cuadro de Conciliacion Fiscal breakdown, and review alerts."""
    by_category: dict[str, float] = {code: 0.0 for code in ALL_CATEGORY_CODES}
    total_credits = 0.0
    total_debits = 0.0
    credits_count = 0
    debits_count = 0
    alerts: list[ReviewAlertItem] = []

    for tx in transactions:
        if tx.movement_type == "NC":
            amount = tx.credit
            total_credits += amount
            credits_count += 1
        else:
            amount = tx.debit
            total_debits += amount
            debits_count += 1

        by_category[tx.category_code] = by_category.get(tx.category_code, 0.0) + amount

        if tx.needs_review:
            alerts.append(
                ReviewAlertItem(
                    excel_row=tx.excel_row,
                    tx_date=tx.tx_date,
                    reference=tx.reference,
                    description=tx.description,
                    movement_type=tx.movement_type,
                    amount=round(amount, 2),
                    assigned_category=tx.category_code,
                    review_reason=tx.review_reason or "Requiere revision manual en Columna H",
                )
            )

    rounded_categories = {code: round(val, 2) for code, val in by_category.items()}
    comision_pm_otros = rounded_categories["COMISION_PM_OTROS"]
    comision_pm_bdv = rounded_categories["COMISION_PM_BDV"]
    comision_transf = rounded_categories["COMISION_TRANSF"]
    comision_pos = rounded_categories["COMISION_POS"]
    comision_otra = rounded_categories["COMISION_OTRA"]
    subtotal_comisiones = round(
        comision_pm_otros + comision_pm_bdv + comision_transf + comision_pos + comision_otra,
        2,
    )
    mto_cta = rounded_categories["MTO_CTA"]
    igtf_impuesto = rounded_categories["IGTF_IMPUESTO"]
    ret_islr = rounded_categories["RET_ISLR"]
    otros_egresos = rounded_categories["OTROS_EGRESOS"]
    total_columna_h = round(igtf_impuesto + otros_egresos, 2)
    total_gastos_deducibles = round(subtotal_comisiones + mto_cta + igtf_impuesto, 2)
    total_cargos_bancarios_fiscales = round(total_gastos_deducibles + ret_islr, 2)

    totals = StatementTotalsSummary(
        total_credits=round(total_credits, 2),
        total_debits=round(total_debits, 2),
        credits_count=credits_count,
        debits_count=debits_count,
        by_category=rounded_categories,
        comision_pm_otros=comision_pm_otros,
        comision_pm_bdv=comision_pm_bdv,
        comision_transf=comision_transf,
        comision_pos=comision_pos,
        comision_otra=comision_otra,
        subtotal_comisiones_bancarias=subtotal_comisiones,
        mto_cta=mto_cta,
        igtf_impuesto=igtf_impuesto,
        ret_islr=ret_islr,
        otros_egresos=otros_egresos,
        total_columna_h=total_columna_h,
        total_gastos_deducibles=total_gastos_deducibles,
        total_cargos_bancarios_fiscales=total_cargos_bancarios_fiscales,
    )
    return totals, alerts


def open_pdf(source: PdfSource):
    """Open a PDF from raw bytes or filesystem path using pdfplumber."""
    if isinstance(source, (bytes, bytearray)):
        return pdfplumber.open(BytesIO(bytes(source)))
    return pdfplumber.open(Path(source))


class BaseBankParser(ABC):
    bank_code: str = ""
    bank_name: str = ""
    sudeban_code: str = ""

    @abstractmethod
    def parse(self, source: PdfSource) -> ParsedStatement:
        """Parse a bank statement PDF (bytes or path) into a normalized ParsedStatement."""
