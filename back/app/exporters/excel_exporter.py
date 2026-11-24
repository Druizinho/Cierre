"""Excel exporter preserving the 3-sheet Cuadro Abuela template formulas."""

from __future__ import annotations

import datetime
import io
from copy import copy
from pathlib import Path
from typing import TYPE_CHECKING

import openpyxl
from openpyxl.styles import PatternFill

if TYPE_CHECKING:
    from app.schemas.statement import ParsedStatement

DEFAULT_TEMPLATE_PATH = (
    Path(__file__).resolve().parents[3]
    / "formatos"
    / "FORMATO_ESTADO_DE_CUENTA_BDV.xlsx"
)
SHEET_MOVIMIENTOS = "1_Movimientos_Diarios_BDV"
SHEET_CUADRO_ABUELA = "2_Cuadro_Abuela_BDV"
TEMPLATE_START_ROW = 8
TEMPLATE_LAST_ROW = 657
TEMPLATE_CAPACITY = TEMPLATE_LAST_ROW - TEMPLATE_START_ROW + 1  # 650 rows

AMBER_REVIEW_FILL = PatternFill(
    start_color="FEF3C7",
    end_color="FEF3C7",
    fill_type="solid",
)


def _copy_row_styles(ws, src_row: int, dst_row: int, max_col: int = 9) -> None:
    for col in range(1, max_col + 1):
        src = ws.cell(src_row, col)
        dst = ws.cell(dst_row, col)
        if src.has_style:
            dst.font = copy(src.font)
            dst.border = copy(src.border)
            dst.fill = copy(src.fill)
            dst.number_format = src.number_format
            dst.protection = copy(src.protection)
            dst.alignment = copy(src.alignment)


def _extend_template_rows(wb: openpyxl.Workbook, end_row: int) -> None:
    ws1 = wb[SHEET_MOVIMIENTOS]
    ws2 = wb[SHEET_CUADRO_ABUELA]
    old_end = str(TEMPLATE_LAST_ROW)
    new_end = str(end_row)

    for r in range(TEMPLATE_LAST_ROW + 1, end_row + 1):
        _copy_row_styles(ws1, TEMPLATE_START_ROW, r, max_col=9)
        ws1.cell(r, 1, r - 7)

    for coord in ("E4", "G4", "I4"):
        val = ws1[coord].value
        if isinstance(val, str) and old_end in val:
            ws1[coord].value = val.replace(old_end, new_end)

    for row in ws2.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("=") and old_end in cell.value:
                cell.value = cell.value.replace(old_end, new_end)

    for dv in ws1.data_validations.dataValidation:
        sqref = str(dv.sqref)
        if old_end in sqref:
            dv.sqref = sqref.replace(old_end, new_end)


def export_statement_to_excel(
    statement: ParsedStatement,
    template_path: str | Path | None = None,
) -> bytes:
    """Populate the Excel template with parsed transactions and return .xlsx bytes."""
    resolved_template = Path(template_path) if template_path is not None else DEFAULT_TEMPLATE_PATH
    if not resolved_template.exists():
        raise FileNotFoundError(f"Excel template not found: {resolved_template}")

    wb = openpyxl.load_workbook(resolved_template)
    ws1 = wb[SHEET_MOVIMIENTOS]
    ws2 = wb[SHEET_CUADRO_ABUELA]

    rif_part = f" | RIF: {statement.rif}" if statement.rif else ""
    ws1["A1"] = f"{statement.bank_name.upper()} ({statement.sudeban_code}) | CONTROL DE ESTADO DE CUENTA"
    ws1["A2"] = (
        f"Empresa: {statement.company_name}{rif_part} | "
        f"Cuenta: {statement.account_number} | Periodo: {statement.period_label}"
    )
    ws1["A3"] = f"RESUMEN Y CONTROL MENSUAL DEL ESTADO DE CUENTA ({statement.bank_name})"
    ws1["D7"] = f"Descripcion del Movimiento ({statement.bank_code})"

    ws2["A1"] = (
        f"{statement.bank_name.upper()} ({statement.sudeban_code}) - "
        "CUADRO DE CONCILIACION DIARIA DE ESTADO DE CUENTA"
    )
    ws2["A2"] = (
        f"Empresa: {statement.company_name}{rif_part} | "
        f"Cuenta: {statement.account_number} | RESUMEN AUTOMATICO POR DIA Y CATEGORIA"
    )

    tx_count = len(statement.transactions)
    if tx_count > TEMPLATE_CAPACITY:
        end_row = 7 + tx_count
        _extend_template_rows(wb, end_row)
    else:
        end_row = TEMPLATE_LAST_ROW

    # Use pure range functions (SMALL + COUNTIF) in Hoja 2 A8:A38 so Excel never
    # injects the implicit intersection '@' operator that breaks AGGREGATE division.
    b_range = f"'{SHEET_MOVIMIENTOS}'!$B$8:$B${end_row}"
    ws2["A8"] = f'=IF(COUNT({b_range})=0,"",MIN({b_range}))'
    for r_day in range(9, 39):
        prev_cell = f"A{r_day - 1}"
        ws2[f"A{r_day}"] = (
            f'=IF({prev_cell}="","",IF(COUNTIF({b_range},">"&{prev_cell})=0,"",'
            f'SMALL({b_range},COUNTIF({b_range},"<="&{prev_cell})+1)))'
        )

    for tx in statement.transactions:
        r = 7 + tx.row_index
        tx_date = tx.tx_date
        if isinstance(tx_date, datetime.datetime):
            tx_date = tx_date.date()

        ws1.cell(r, 1, tx.row_index)

        c_date = ws1.cell(r, 2, tx_date)
        c_date.number_format = "DD/MM/YYYY"

        c_ref = ws1.cell(r, 3, str(tx.reference or ""))
        c_ref.number_format = "@"

        ws1.cell(r, 4, tx.description)
        ws1.cell(r, 5, tx.movement_type)
        ws1.cell(r, 6, float(tx.debit))
        ws1.cell(r, 7, float(tx.credit))

        c_man = ws1.cell(r, 8, None)
        if tx.needs_review:
            c_man.fill = copy(AMBER_REVIEW_FILL)

        ws1.cell(r, 9, f'=IF(LEN(TRIM(H{r}))>0,TRIM(H{r}),"{tx.category_code}")')

    first_blank_row = TEMPLATE_START_ROW + tx_count
    for r in range(first_blank_row, end_row + 1):
        for col in range(2, 9):
            ws1.cell(r, col, None)
        ws1.cell(
            r,
            9,
            f'=IF(AND(ISBLANK(B{r}),ISBLANK(D{r}),N(F{r})=0,N(G{r})=0),"",'
            f'IF(LEN(TRIM(H{r}))>0,TRIM(H{r}),""))',
        )

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def save_statement_excel(
    statement: ParsedStatement,
    output_path: str | Path,
    template_path: str | Path | None = None,
) -> Path:
    """Export statement to Excel and write it to disk, returning the output Path."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = export_statement_to_excel(statement, template_path=template_path)
    try:
        target.write_bytes(data)
        return target
    except PermissionError:
        fallback = target.with_name(f"{target.stem}_ACTUALIZADO{target.suffix}")
        fallback.write_bytes(data)
        return fallback
