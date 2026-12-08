"""Excel exporter preserving the 4-sheet Cuadro de Conciliacion Fiscal workbook and live Otros Egresos tab."""

from __future__ import annotations

import datetime
import io
from collections import defaultdict
from copy import copy
from pathlib import Path
from typing import TYPE_CHECKING
import xml.etree.ElementTree as ET
import zipfile

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.datetime import to_excel
from openpyxl.workbook.properties import CalcProperties

if TYPE_CHECKING:
    from openpyxl.worksheet.worksheet import Worksheet

    from app.schemas.statement import ParsedStatement

DEFAULT_TEMPLATE_PATH = (
    Path(__file__).resolve().parents[3]
    / "formatos"
    / "FORMATO_ESTADO_DE_CUENTA_BDV.xlsx"
)
SHEET_MOVIMIENTOS = "1_Movimientos_Diarios"
SHEET_CONCILIACION = "2_Conciliacion_Fiscal"
SHEET_OTROS_EGRESOS = "3_Otros_Egresos"
SHEET_GUIA_USO = "4_Guia_Uso_Diario"
LEGACY_SHEET_MOVIMIENTOS = "1_Movimientos_Diarios_BDV"
LEGACY_SHEETS_CONCILIACION: tuple[str, ...] = ("2_Cuadro_Abuela_BDV", "2_Cuadro_Abuela")
LEGACY_SHEET_GUIA = "3_Guia_Uso_Diario"
_LEGACY_TEXT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("1_Movimientos_Diarios_BDV", SHEET_MOVIMIENTOS),
    ("2_Cuadro_Abuela_BDV", SHEET_CONCILIACION),
    ("2_Cuadro_Abuela", SHEET_CONCILIACION),
    ("[AUTO] Columna Cuadro Abuela", "[AUTO] Categoria Contable"),
    ("CUADRO DE ABUELA", "CUADRO DE CONCILIACION FISCAL"),
    ("CUADRO ABUELA", "CUADRO DE CONCILIACION FISCAL"),
    ("Cuadro de Abuela", "Cuadro de Conciliacion Fiscal"),
    ("Cuadro Abuela", "Cuadro de Conciliacion Fiscal"),
    (
        "5. Otras Comisiones y Servicios Bancarios BDV [COMISION_OTRA]",
        "5. Otras Comisiones y Servicios Bancarios [COMISION_OTRA]",
    ),
    (
        "Cargo mensual por mantenimiento de cuenta juridica BDV",
        "Cargo mensual por mantenimiento de cuenta juridica",
    ),
)
_LEGACY_SHEET_NAME_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("1_Movimientos_Diarios_BDV", SHEET_MOVIMIENTOS),
    ("2_Cuadro_Abuela_BDV", SHEET_CONCILIACION),
    ("2_Cuadro_Abuela", SHEET_CONCILIACION),
)
TEMPLATE_START_ROW = 8
TEMPLATE_LAST_ROW = 657
TEMPLATE_CAPACITY = TEMPLATE_LAST_ROW - TEMPLATE_START_ROW + 1  # 650 rows

NAVY_FILL = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
SLATE_FILL = PatternFill(start_color="334E68", end_color="334E68", fill_type="solid")
BANNER_FILL = PatternFill(start_color="D9E2EC", end_color="D9E2EC", fill_type="solid")
WHITE_FILL = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
AMBER_REVIEW_FILL = PatternFill(
    start_color="FEF3C7",
    end_color="FEF3C7",
    fill_type="solid",
)

TITLE_FONT = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
SUBTITLE_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
HEADER_FONT = Font(name="Calibri", size=9, bold=True, color="FFFFFF")
BANNER_BOLD_FONT = Font(name="Calibri", size=9, bold=True, color="1B365D")
BODY_FONT = Font(name="Calibri", size=10, bold=False, color="1A1A1A")
BODY_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="1A1A1A")

_BORDER_SIDE = Side(style="thin", color="CBD5E1")
THIN_BORDER = Border(
    left=_BORDER_SIDE,
    right=_BORDER_SIDE,
    top=_BORDER_SIDE,
    bottom=_BORDER_SIDE,
)

ALIGN_LEFT_CENTER = Alignment(horizontal="left", vertical="center", wrap_text=True)
ALIGN_CENTER_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
ALIGN_RIGHT_CENTER = Alignment(horizontal="right", vertical="center")
ALIGN_CENTER_TOP = Alignment(horizontal="center", vertical="top", wrap_text=True)
ALIGN_LEFT_TOP = Alignment(horizontal="left", vertical="top", wrap_text=True)

OTROS_COL_WIDTHS = {
    "A": 6,
    "B": 12,
    "C": 13,
    "D": 18,
    "E": 44,
    "F": 10,
    "G": 18,
    "H": 26,
    "I": 22,
}

GUIA_COL_WIDTHS = {
    "A": 6,
    "B": 30,
    "C": 68,
    "D": 36,
}

GUIA_STEPS: tuple[tuple[int, str, str, str, float], ...] = (
    (
        1,
        "Estructura del Libro de 4 Pestanas",
        (
            "1_Movimientos_Diarios registra el libro diario completo desde la fila 8; "
            "2_Conciliacion_Fiscal consolida totales por dia activo y presenta el desglose fiscal/bancario de 11 filas; "
            "3_Otros_Egresos audita en detalle cada cargo clasificado inicialmente como OTROS_EGRESOS; "
            "4_Guia_Uso_Diario documenta las reglas operativas del libro."
        ),
        (
            "Las cuatro hojas estan vinculadas mediante formulas nativas de Excel; "
            "cualquier ajuste en Columna H de Hoja 1 actualiza Hoja 2 y Hoja 3 al instante."
        ),
        62.0,
    ),
    (
        2,
        "Procesamiento Automatico Multibanco y Capacidad Dinamica",
        (
            "La plataforma procesa automaticamente estados de cuenta PDF multibanco "
            "(BDV 0102, BDT 0175, Bancamiga 0172 y nuevos bancos SUDEBAN) sin carga ni copia manual, "
            "poblando movimientos desde la fila 8 de 1_Movimientos_Diarios."
        ),
        (
            "Si el periodo supera las 650 filas base (filas 8..657), el exportador expande "
            "estilos, validaciones y rangos de formulas en Hoja 1, Hoja 2 y Hoja 3 dinamicamente."
        ),
        58.0,
    ),
    (
        3,
        "Alertas en la Web y Reclasificacion Manual en Columna H",
        (
            "Use el buscador de alertas en la plataforma web (por concepto, monto, referencia, fecha o fila) "
            "para ubicar movimientos pendientes. En Excel, reclasifique eligiendo uno de los 13 codigos "
            "en la lista desplegable de la Columna H (Categoria Manual - Opcional), resaltada en ambar."
        ),
        (
            "No modifique la Columna I ([AUTO] Categoria Contable): prioriza automaticamente "
            "el valor elegido en Columna H y conserva la clasificacion base si H queda vacia."
        ),
        66.0,
    ),
    (
        4,
        "Auditoria de 3_Otros_Egresos Vinculada en Vivo",
        (
            "La pestana 3_Otros_Egresos lista todos los cargos exportados inicialmente como OTROS_EGRESOS "
            "indicando su Fila Hoja 1 exacta. Al reclasificar una fila en Columna H de 1_Movimientos_Diarios, "
            "la fila refleja la nueva categoria vigente y descuenta su monto en vivo."
        ),
        (
            "El KPI Total Vigente Otros Egresos (I4) y el total de tabla coinciden exactamente "
            "con la Fila 53 de 2_Conciliacion_Fiscal (celda de control I5)."
        ),
        64.0,
    ),
    (
        5,
        "Catalogo de los 13 Codigos Contables Universales",
        (
            "Ingresos (NC - 4 codigos): PAGO_MOVIL, LIQ_POS, ABONO_INT, OTROS_CREDITOS. "
            "Egresos, comisiones y tributos (ND - 9 codigos): MTO_CTA, COMISION_PM_OTROS, "
            "COMISION_PM_BDV (pago movil mismo banco / C2P), COMISION_TRANSF, COMISION_POS, "
            "COMISION_OTRA, IGTF_IMPUESTO, RET_ISLR y OTROS_EGRESOS."
        ),
        (
            "Los 13 codigos estan cargados en la validacion desplegable de Columna H de Hoja 1 "
            "y mapeados en las columnas y filas de 2_Conciliacion_Fiscal."
        ),
        70.0,
    ),
    (
        6,
        "Inmunidad de Signo, Fechas y Referencias",
        (
            "La Columna B de Hoja 1 usa formato DD/MM/YYYY, la Columna C conserva formato Texto (@) "
            "para preservar ceros iniciales en referencias bancarias y la Columna F (Debitos) "
            "acepta montos positivos o negativos segun el extracto del banco."
        ),
        (
            "Las formulas SUMIFS aplican (>0) - (<0) sobre Columna F en Hoja 1, Hoja 2 y Hoja 3, "
            "garantizando totales positivos exactos sin importar el signo registrado."
        ),
        60.0,
    ),
    (
        7,
        "Lectura Contable y Fiscal de 2_Conciliacion_Fiscal",
        (
            "Las filas 8..38 compactan solo dias activos mediante MIN y SMALL/COUNTIF (compatible Excel 2016+). "
            "El bloque inferior (filas 41..54) desglosa Subtotal Comisiones (fila 47), Mantenimiento MTO_CTA (fila 48), "
            "IGTF_IMPUESTO (fila 49), Total Gastos Bancarios Deducibles ISLR (fila 51), RET_ISLR 5% anticipo no gasto (fila 50), "
            "Total Cargos del Mes (fila 52), OTROS_EGRESOS (fila 53) y Total Columna H (fila 54)."
        ),
        (
            "Cuadre contable automatico: Fila 47 = Total Columna F; Fila 51 = Gastos Deducibles ISLR; "
            "Fila 52 = Fila 51 + Fila 50; Fila 54 = Fila 49 + Fila 53 = Total Columna H."
        ),
        72.0,
    ),
    (
        8,
        "Reglas de Integridad e Impresion",
        (
            "Nunca sobreescriba celdas ni columnas marcadas [AUTO] (Columna I en Hoja 1, "
            "Columnas H..I y KPIs superiores en 3_Otros_Egresos, ni las formulas de 2_Conciliacion_Fiscal). "
            "Para imprimir o archivar en PDF presione Ctrl + P directamente en cada pestana."
        ),
        (
            "Todas las hojas del libro vienen preconfiguradas en orientacion Carta Horizontal "
            "(fitToWidth = 1) listas para revision gerencial y auditoria."
        ),
        58.0,
    ),
)


def _format_statement_subtitle(statement: ParsedStatement) -> str:
    rif_part = f" | RIF: {statement.rif}" if statement.rif else ""
    return (
        f"Empresa: {statement.company_name}{rif_part} | "
        f"Cuenta: {statement.account_number} | Periodo: {statement.period_label}"
    )


def _style_merged_band(
    ws: Worksheet,
    row_idx: int,
    start_col: int,
    end_col: int,
    *,
    font: Font,
    fill: PatternFill,
    alignment: Alignment = ALIGN_LEFT_CENTER,
    border: Border | None = THIN_BORDER,
) -> None:
    if end_col > start_col:
        ws.merge_cells(
            start_row=row_idx,
            start_column=start_col,
            end_row=row_idx,
            end_column=end_col,
        )
    for col in range(start_col, end_col + 1):
        cell = ws.cell(row_idx, col)
        cell.font = copy(font)
        cell.fill = copy(fill)
        cell.alignment = copy(alignment)
        if border is not None:
            cell.border = copy(border)


def _configure_print_setup(
    ws: Worksheet,
    *,
    fit_to_height: int,
    freeze_panes: str | None = None,
    print_title_rows: str | None = None,
) -> None:
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = fit_to_height
    if freeze_panes:
        ws.freeze_panes = freeze_panes
    if print_title_rows:
        ws.print_title_rows = print_title_rows


def _prepare_extra_sheets(wb: openpyxl.Workbook) -> tuple[Worksheet, Worksheet]:
    """Remove legacy/existing extra sheets and recreate sheets 3 and 4 cleanly."""
    for name in (SHEET_OTROS_EGRESOS, LEGACY_SHEET_GUIA, SHEET_GUIA_USO):
        if name in wb.sheetnames:
            del wb[name]
    ws3 = wb.create_sheet(title=SHEET_OTROS_EGRESOS, index=2)
    ws4 = wb.create_sheet(title=SHEET_GUIA_USO, index=3)
    return ws3, ws4


def _rewrite_legacy_text(text: str) -> str:
    updated = text
    for old, new in _LEGACY_TEXT_REPLACEMENTS:
        if old in updated:
            updated = updated.replace(old, new)
    return updated


def _rewrite_legacy_sheet_refs(text: str) -> str:
    updated = text
    for old, new in _LEGACY_SHEET_NAME_REPLACEMENTS:
        if old in updated:
            updated = updated.replace(old, new)
    return updated


def _migrate_template_workbook(wb: openpyxl.Workbook) -> tuple[Worksheet, Worksheet]:
    """Idempotently migrate legacy Hoja 1/2 sheet names, formulas, banners, and defined names."""
    if SHEET_MOVIMIENTOS in wb.sheetnames:
        ws1 = wb[SHEET_MOVIMIENTOS]
    elif LEGACY_SHEET_MOVIMIENTOS in wb.sheetnames:
        ws1 = wb[LEGACY_SHEET_MOVIMIENTOS]
        ws1.title = SHEET_MOVIMIENTOS
    else:
        raise KeyError(
            f"Missing Hoja 1 ({SHEET_MOVIMIENTOS} or {LEGACY_SHEET_MOVIMIENTOS}) in workbook"
        )

    if SHEET_CONCILIACION in wb.sheetnames:
        ws2 = wb[SHEET_CONCILIACION]
    else:
        legacy_ws2_name = next(
            (name for name in LEGACY_SHEETS_CONCILIACION if name in wb.sheetnames),
            None,
        )
        if legacy_ws2_name is None:
            raise KeyError(
                f"Missing Hoja 2 ({SHEET_CONCILIACION} or {LEGACY_SHEETS_CONCILIACION}) in workbook"
            )
        ws2 = wb[legacy_ws2_name]
        ws2.title = SHEET_CONCILIACION

    ws1["I7"] = "[AUTO] Categoria Contable"
    ws2["E7"] = "CREDITO / PAGO MOVIL Y TRANSF. BS."

    for ws in (ws1, ws2):
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    rewritten = _rewrite_legacy_text(cell.value)
                    if rewritten != cell.value:
                        cell.value = rewritten

        if ws.print_area:
            raw_area = str(ws.print_area)
            rewritten_area = _rewrite_legacy_sheet_refs(raw_area)
            if rewritten_area != raw_area:
                range_only = rewritten_area.split("!")[-1]
                ws.print_area = range_only

        for hf_attr in (
            "oddHeader",
            "oddFooter",
            "evenHeader",
            "evenFooter",
            "firstHeader",
            "firstFooter",
        ):
            hf = getattr(ws, hf_attr, None)
            if hf is None:
                continue
            for slot in ("left", "center", "right"):
                part = getattr(hf, slot, None)
                if part is not None and isinstance(part.text, str) and part.text:
                    rewritten = _rewrite_legacy_text(part.text)
                    if rewritten != part.text:
                        part.text = rewritten

    for defn in wb.defined_names.values():
        if isinstance(defn.attr_text, str):
            rewritten = _rewrite_legacy_sheet_refs(defn.attr_text)
            if rewritten != defn.attr_text:
                defn.attr_text = rewritten

    for ws in wb.worksheets:
        for defn in ws.defined_names.values():
            if isinstance(defn.attr_text, str):
                rewritten = _rewrite_legacy_sheet_refs(defn.attr_text)
                if rewritten != defn.attr_text:
                    defn.attr_text = rewritten

    return ws1, ws2


def _populate_otros_egresos_sheet(
    ws3: Worksheet,
    statement: ParsedStatement | None,
    end_row: int,
) -> None:
    """Populate 3_Otros_Egresos with live formulas linked to Hoja 1 and Cuadro de Conciliacion Fiscal."""
    for col_letter, width in OTROS_COL_WIDTHS.items():
        ws3.column_dimensions[col_letter].width = width

    otros_txs = [
        tx
        for tx in (statement.transactions if statement else [])
        if tx.category_code == "OTROS_EGRESOS"
    ]

    ws3["A1"] = (
        f"{statement.bank_name.upper()} ({statement.sudeban_code}) - "
        "DETALLE DE OTROS EGRESOS [OTROS_EGRESOS]"
        if statement is not None
        else "CONTROL MULTIBANCO (SUDEBAN) - DETALLE DE OTROS EGRESOS [OTROS_EGRESOS]"
    )
    ws3.row_dimensions[1].height = 28
    _style_merged_band(ws3, 1, 1, 9, font=TITLE_FONT, fill=NAVY_FILL, border=None)

    ws3["A2"] = (
        _format_statement_subtitle(statement)
        if statement is not None
        else "Plantilla Maestra Multibanco | Desglose Automatico Vinculado a Hoja 1 y Cuadro de Conciliacion Fiscal"
    )
    ws3.row_dimensions[2].height = 22
    _style_merged_band(ws3, 2, 1, 9, font=SUBTITLE_FONT, fill=SLATE_FILL, border=None)

    ws3["A3"] = (
        f"DESGLOSE VINCULADO EN VIVO A {SHEET_MOVIMIENTOS} (Columna H / I) "
        f"Y CONCILIADO CON {SHEET_CONCILIACION} (Fila 53)"
    )
    ws3.row_dimensions[3].height = 18
    _style_merged_band(ws3, 3, 1, 9, font=BANNER_BOLD_FONT, fill=BANNER_FILL)

    # Row 4 KPIs
    ws3.row_dimensions[4].height = 22
    ws3["A4"] = "Movimientos Iniciales Exportados:"
    _style_merged_band(ws3, 4, 1, 2, font=BANNER_BOLD_FONT, fill=BANNER_FILL)
    ws3["C4"] = len(otros_txs)
    ws3["C4"].font = copy(BODY_BOLD_FONT)
    ws3["C4"].fill = copy(WHITE_FILL)
    ws3["C4"].border = copy(THIN_BORDER)
    ws3["C4"].alignment = copy(ALIGN_RIGHT_CENTER)
    ws3["C4"].number_format = "#,##0"

    ws3["D4"] = "Movimientos Activos [OTROS_EGRESOS]:"
    _style_merged_band(ws3, 4, 4, 5, font=BANNER_BOLD_FONT, fill=BANNER_FILL)
    ws3["F4"] = f'=COUNTIF(\'{SHEET_MOVIMIENTOS}\'!$I$8:$I${end_row},"OTROS_EGRESOS")'
    ws3["F4"].font = copy(BODY_BOLD_FONT)
    ws3["F4"].fill = copy(WHITE_FILL)
    ws3["F4"].border = copy(THIN_BORDER)
    ws3["F4"].alignment = copy(ALIGN_RIGHT_CENTER)
    ws3["F4"].number_format = "#,##0"

    ws3["G4"] = "Total Vigente Otros Egresos (Bs.):"
    _style_merged_band(ws3, 4, 7, 8, font=BANNER_BOLD_FONT, fill=BANNER_FILL)
    ws3["I4"] = (
        f'=SUMIFS(\'{SHEET_MOVIMIENTOS}\'!$F$8:$F${end_row},'
        f'\'{SHEET_MOVIMIENTOS}\'!$I$8:$I${end_row},"OTROS_EGRESOS",'
        f'\'{SHEET_MOVIMIENTOS}\'!$F$8:$F${end_row},">0")'
        f'-SUMIFS(\'{SHEET_MOVIMIENTOS}\'!$F$8:$F${end_row},'
        f'\'{SHEET_MOVIMIENTOS}\'!$I$8:$I${end_row},"OTROS_EGRESOS",'
        f'\'{SHEET_MOVIMIENTOS}\'!$F$8:$F${end_row},"<0")'
    )
    ws3["I4"].font = copy(BODY_BOLD_FONT)
    ws3["I4"].fill = copy(WHITE_FILL)
    ws3["I4"].border = copy(THIN_BORDER)
    ws3["I4"].alignment = copy(ALIGN_RIGHT_CENTER)
    ws3["I4"].number_format = "#,##0.00"

    # Row 5 KPIs
    ws3.row_dimensions[5].height = 22
    ws3["A5"] = "Reclasificados Manualmente en Hoja 1 (Columna H):"
    _style_merged_band(ws3, 5, 1, 5, font=BANNER_BOLD_FONT, fill=BANNER_FILL)
    ws3["F5"] = (
        f'=COUNTIF(H8:H{7 + len(otros_txs)},"<>OTROS_EGRESOS")'
        if otros_txs
        else 0
    )
    ws3["F5"].font = copy(BODY_BOLD_FONT)
    ws3["F5"].fill = copy(WHITE_FILL)
    ws3["F5"].border = copy(THIN_BORDER)
    ws3["F5"].alignment = copy(ALIGN_RIGHT_CENTER)
    ws3["F5"].number_format = "#,##0"

    ws3["G5"] = "Control Conciliacion Fiscal (Fila 53 Bs.):"
    _style_merged_band(ws3, 5, 7, 8, font=BANNER_BOLD_FONT, fill=BANNER_FILL)
    ws3["I5"] = f"='{SHEET_CONCILIACION}'!E53"
    ws3["I5"].font = copy(BODY_BOLD_FONT)
    ws3["I5"].fill = copy(WHITE_FILL)
    ws3["I5"].border = copy(THIN_BORDER)
    ws3["I5"].alignment = copy(ALIGN_RIGHT_CENTER)
    ws3["I5"].number_format = "#,##0.00"

    # Row 6 spacer
    ws3.row_dimensions[6].height = 8

    # Row 7 table headers
    bank_label = statement.bank_code if statement is not None else "BANCO"
    headers = (
        "#",
        "Fila Hoja 1",
        "Fecha",
        "Referencia",
        f"Concepto / Descripcion ({bank_label})",
        "Tipo Mov",
        "Monto Original (Bs.)",
        "[AUTO] Categoria Vigente (Hoja 1)",
        "[AUTO] Monto Vigente Otros Egresos (Bs.)",
    )
    ws3.row_dimensions[7].height = 24
    for col_idx, header_text in enumerate(headers, start=1):
        cell = ws3.cell(7, col_idx, header_text)
        cell.font = copy(HEADER_FONT)
        cell.fill = copy(NAVY_FILL)
        cell.border = copy(THIN_BORDER)
        cell.alignment = copy(ALIGN_CENTER_CENTER)

    if otros_txs:
        for idx, tx in enumerate(otros_txs):
            row_idx = 8 + idx
            src_row = 7 + tx.row_index
            tx_date = (
                tx.tx_date.date()
                if isinstance(tx.tx_date, datetime.datetime)
                else tx.tx_date
            )
            row_fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL

            c_num = ws3.cell(row_idx, 1, idx + 1)
            c_num.number_format = "0"
            c_num.alignment = copy(ALIGN_CENTER_CENTER)

            c_src = ws3.cell(row_idx, 2, src_row)
            c_src.number_format = "0"
            c_src.alignment = copy(ALIGN_CENTER_CENTER)

            c_date = ws3.cell(row_idx, 3, tx_date)
            c_date.number_format = "DD/MM/YYYY"
            c_date.alignment = copy(ALIGN_CENTER_CENTER)

            c_ref = ws3.cell(row_idx, 4, str(tx.reference or ""))
            c_ref.number_format = "@"
            c_ref.alignment = copy(ALIGN_CENTER_CENTER)

            c_desc = ws3.cell(row_idx, 5, tx.description)
            c_desc.alignment = copy(ALIGN_LEFT_CENTER)

            c_mov = ws3.cell(row_idx, 6, tx.movement_type)
            c_mov.alignment = copy(ALIGN_CENTER_CENTER)

            amount_val = float(abs(tx.debit) if tx.movement_type == "ND" else abs(tx.credit))
            c_amt = ws3.cell(row_idx, 7, amount_val)
            c_amt.number_format = "#,##0.00"
            c_amt.alignment = copy(ALIGN_RIGHT_CENTER)

            c_cat = ws3.cell(row_idx, 8, f"='{SHEET_MOVIMIENTOS}'!I{src_row}")
            c_cat.alignment = copy(ALIGN_CENTER_CENTER)

            c_act = ws3.cell(row_idx, 9, f'=IF(H{row_idx}="OTROS_EGRESOS",G{row_idx},0)')
            c_act.number_format = "#,##0.00"
            c_act.alignment = copy(ALIGN_RIGHT_CENTER)

            for col_idx in range(1, 10):
                cell = ws3.cell(row_idx, col_idx)
                cell.font = copy(BODY_FONT)
                cell.border = copy(THIN_BORDER)
                cell.fill = copy(
                    AMBER_REVIEW_FILL if (col_idx == 8 and tx.needs_review) else row_fill
                )
    else:
        ws3.row_dimensions[8].height = 22
        ws3["A8"] = "Sin movimientos clasificados inicialmente como OTROS_EGRESOS en este periodo."
        _style_merged_band(ws3, 8, 1, 6, font=BODY_FONT, fill=WHITE_FILL)

        ws3["G8"] = 0.0
        ws3["G8"].number_format = "#,##0.00"
        ws3["G8"].alignment = copy(ALIGN_RIGHT_CENTER)

        ws3["H8"] = "SIN_PENDIENTES"
        ws3["H8"].alignment = copy(ALIGN_CENTER_CENTER)

        ws3["I8"] = 0.0
        ws3["I8"].number_format = "#,##0.00"
        ws3["I8"].alignment = copy(ALIGN_RIGHT_CENTER)

        for col_idx in (7, 8, 9):
            cell = ws3.cell(8, col_idx)
            cell.font = copy(BODY_FONT)
            cell.fill = copy(WHITE_FILL)
            cell.border = copy(THIN_BORDER)

    total_row = (7 + len(otros_txs) + 1) if otros_txs else 9
    ws3.row_dimensions[total_row].height = 22
    ws3.cell(total_row, 1, "TOTAL OTROS EGRESOS EXPORTADOS")
    _style_merged_band(ws3, total_row, 1, 6, font=BANNER_BOLD_FONT, fill=BANNER_FILL)

    c_tot_orig = ws3.cell(total_row, 7, f"=SUM(G8:G{total_row - 1})")
    c_tot_orig.number_format = "#,##0.00"
    c_tot_orig.alignment = copy(ALIGN_RIGHT_CENTER)

    c_tot_cnt = ws3.cell(
        total_row,
        8,
        f'=COUNTIF(H8:H{total_row - 1},"OTROS_EGRESOS")' if otros_txs else 0,
    )
    c_tot_cnt.number_format = "#,##0"
    c_tot_cnt.alignment = copy(ALIGN_CENTER_CENTER)

    c_tot_vig = ws3.cell(total_row, 9, f"=SUM(I8:I{total_row - 1})")
    c_tot_vig.number_format = "#,##0.00"
    c_tot_vig.alignment = copy(ALIGN_RIGHT_CENTER)

    for col_idx in (7, 8, 9):
        cell = ws3.cell(total_row, col_idx)
        cell.font = copy(BANNER_BOLD_FONT)
        cell.fill = copy(BANNER_FILL)
        cell.border = copy(THIN_BORDER)

    _configure_print_setup(
        ws3,
        fit_to_height=0,
        freeze_panes="A8",
        print_title_rows="1:7",
    )


def _populate_guia_uso_sheet(
    ws4: Worksheet,
    statement: ParsedStatement | None,
) -> None:
    """Populate 4_Guia_Uso_Diario with modern multibanco operational guidance."""
    for col_letter, width in GUIA_COL_WIDTHS.items():
        ws4.column_dimensions[col_letter].width = width

    ws4["A1"] = (
        f"GUIA DE USO DIARIO Y CONCILIACION CONTABLE | "
        f"{statement.bank_name.upper()} ({statement.sudeban_code})"
        if statement is not None
        else "GUIA DE USO DIARIO Y CONCILIACION CONTABLE MULTIBANCO (SUDEBAN)"
    )
    ws4.row_dimensions[1].height = 28
    _style_merged_band(ws4, 1, 1, 4, font=TITLE_FONT, fill=NAVY_FILL, border=None)

    ws4["A2"] = (
        _format_statement_subtitle(statement)
        if statement is not None
        else (
            f"Libro Automatizado de 4 Hojas: {SHEET_MOVIMIENTOS} | "
            f"{SHEET_CONCILIACION} | {SHEET_OTROS_EGRESOS} | {SHEET_GUIA_USO}"
        )
    )
    ws4.row_dimensions[2].height = 22
    _style_merged_band(ws4, 2, 1, 4, font=SUBTITLE_FONT, fill=SLATE_FILL, border=None)

    ws4.row_dimensions[3].height = 8

    guia_headers = (
        "Paso",
        "Actividad / Regla Operativa",
        "Instruccion Detallada",
        "Comportamiento Automatico en Excel",
    )
    ws4.row_dimensions[4].height = 24
    for col_idx, header_text in enumerate(guia_headers, start=1):
        cell = ws4.cell(4, col_idx, header_text)
        cell.font = copy(HEADER_FONT)
        cell.fill = copy(NAVY_FILL)
        cell.border = copy(THIN_BORDER)
        cell.alignment = copy(ALIGN_CENTER_CENTER)

    for idx, (step_num, title, detail, behavior, row_height) in enumerate(GUIA_STEPS):
        row_idx = 5 + idx
        ws4.row_dimensions[row_idx].height = row_height
        row_fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL

        c_step = ws4.cell(row_idx, 1, step_num)
        c_step.alignment = copy(ALIGN_CENTER_TOP)

        c_title = ws4.cell(row_idx, 2, title)
        c_title.alignment = copy(ALIGN_LEFT_TOP)

        c_detail = ws4.cell(row_idx, 3, detail)
        c_detail.alignment = copy(ALIGN_LEFT_TOP)

        c_behavior = ws4.cell(row_idx, 4, behavior)
        c_behavior.alignment = copy(ALIGN_LEFT_TOP)

        for col_idx in range(1, 5):
            cell = ws4.cell(row_idx, col_idx)
            cell.font = copy(BODY_BOLD_FONT if col_idx == 2 else BODY_FONT)
            cell.fill = copy(row_fill)
            cell.border = copy(THIN_BORDER)

    _configure_print_setup(ws4, fit_to_height=1)


def _neutralize_master_headers(wb: openpyxl.Workbook) -> None:
    """Replace legacy demo banner text and metadata in sheets 1 and 2 without altering formulas or styles."""
    ws1 = wb[SHEET_MOVIMIENTOS]
    ws2 = wb[SHEET_CONCILIACION]
    ws1["A1"] = "CONTROL MULTIBANCO (SUDEBAN) | CONTROL DE ESTADO DE CUENTA"
    ws1["A2"] = "Plantilla Maestra Multibanco | Cuenta: N/A | Periodo: Mensual"
    ws1["A3"] = "RESUMEN Y CONTROL MENSUAL DEL ESTADO DE CUENTA (MULTIBANCO)"
    ws1["D7"] = "Descripcion del Movimiento (BANCO)"
    ws1["I7"] = "[AUTO] Categoria Contable"
    ws2["A1"] = "CONTROL MULTIBANCO (SUDEBAN) - CUADRO DE CONCILIACION DIARIA DE ESTADO DE CUENTA"
    ws2["A2"] = "Plantilla Maestra Multibanco | RESUMEN AUTOMATICO POR DIA Y CATEGORIA"
    ws2["E7"] = "CREDITO / PAGO MOVIL Y TRANSF. BS."
    ws2["A46"] = "5. Otras Comisiones y Servicios Bancarios [COMISION_OTRA]"
    ws2["F48"] = "Cargo mensual por mantenimiento de cuenta juridica"
    ws1.oddHeader.left.text = "Control Multibanco (SUDEBAN) - Movimientos Diarios"
    ws2.oddHeader.left.text = "Control Multibanco (SUDEBAN) - Cuadro de Conciliacion Fiscal"

    wb.properties.title = "Control Multibanco SUDEBAN - Conciliacion Fiscal"
    wb.properties.subject = "Conciliacion Bancaria y Fiscal Multibanco"
    wb.properties.description = (
        "Plantilla maestra multibanco de 4 hojas vinculadas con formulas nativas de Excel"
    )
    wb.properties.keywords = "SUDEBAN, Conciliacion Fiscal, Multibanco, Excel"
    wb.properties.creator = "Cierre Contable"
    wb.properties.lastModifiedBy = "Cierre Contable"


def _configure_workbook_calculation(wb: openpyxl.Workbook) -> None:
    """Configure auto calculation and recalculation on load for Excel compatibility."""
    if wb.calculation is None:
        wb.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True)
    else:
        wb.calculation.calcMode = "auto"
        wb.calculation.fullCalcOnLoad = True


def _format_cached_number(val: int | float) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        return str(val)
    rounded = round(float(val), 2)
    if rounded == 0.0:
        return "0"
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _compute_cached_values_map(
    statement: ParsedStatement | None,
    end_row: int,
) -> dict[str, dict[str, str | int | float]]:
    """Compute exact cached values for every formula cell across sheets 1, 2, and 3."""
    txs = statement.transactions if statement is not None else []

    sheet1_vals: dict[str, str | int | float] = {
        "E4": round(sum(float(tx.debit) for tx in txs), 2) if txs else 0,
        "G4": round(sum(float(tx.credit) for tx in txs), 2) if txs else 0,
        "I4": len(txs),
    }
    for tx in txs:
        sheet1_vals[f"I{7 + tx.row_index}"] = tx.category_code
    for r in range(TEMPLATE_START_ROW + len(txs), end_row + 1):
        sheet1_vals[f"I{r}"] = ""

    txs_by_date: dict[datetime.date, list] = defaultdict(list)
    cat_debits: dict[str, float] = defaultdict(float)
    for tx in txs:
        d = tx.tx_date.date() if isinstance(tx.tx_date, datetime.datetime) else tx.tx_date
        txs_by_date[d].append(tx)
        cat_debits[tx.category_code] += float(tx.debit)

    active_dates = sorted(txs_by_date.keys())[:31]
    sheet2_vals: dict[str, str | int | float] = {"C4": len(active_dates)}
    col_totals: dict[str, float] = {
        col: 0.0 for col in ("B", "C", "D", "E", "F", "G", "H", "I")
    }

    for idx in range(31):
        r = 8 + idx
        if idx < len(active_dates):
            d = active_dates[idx]
            day_txs = txs_by_date[d]
            b_val = round(
                sum(float(tx.debit) for tx in day_txs if tx.category_code == "MTO_CTA"),
                2,
            )
            c_val = round(
                sum(float(tx.credit) for tx in day_txs if tx.category_code == "ABONO_INT"),
                2,
            )
            d_val = round(
                sum(float(tx.debit) for tx in day_txs if tx.category_code == "RET_ISLR"),
                2,
            )
            e_val = round(
                sum(float(tx.credit) for tx in day_txs if tx.category_code == "PAGO_MOVIL"),
                2,
            )
            f_val = round(
                sum(
                    float(tx.debit)
                    for tx in day_txs
                    if tx.category_code.startswith("COMISION")
                ),
                2,
            )
            g_val = round(
                sum(
                    float(tx.credit)
                    for tx in day_txs
                    if tx.category_code in ("LIQ_POS", "OTROS_CREDITOS")
                ),
                2,
            )
            h_val = round(
                sum(
                    float(tx.debit)
                    for tx in day_txs
                    if tx.category_code in ("OTROS_EGRESOS", "IGTF_IMPUESTO")
                ),
                2,
            )
            i_val = round(
                (c_val + e_val + g_val) - (b_val + d_val + f_val + h_val),
                2,
            )
            day_row = {
                "A": int(round(to_excel(d))),
                "B": b_val,
                "C": c_val,
                "D": d_val,
                "E": e_val,
                "F": f_val,
                "G": g_val,
                "H": h_val,
                "I": i_val,
            }
            for col_letter, val in day_row.items():
                sheet2_vals[f"{col_letter}{r}"] = val
                if col_letter in col_totals:
                    col_totals[col_letter] += float(val)
        else:
            for col_letter in ("A", "B", "C", "D", "E", "F", "G", "H", "I"):
                sheet2_vals[f"{col_letter}{r}"] = ""

    for col_letter in ("B", "C", "D", "E", "F", "G", "H", "I"):
        sheet2_vals[f"{col_letter}39"] = round(col_totals[col_letter], 2)

    e42 = round(cat_debits.get("COMISION_PM_OTROS", 0.0), 2)
    e43 = round(cat_debits.get("COMISION_PM_BDV", 0.0), 2)
    e44 = round(cat_debits.get("COMISION_TRANSF", 0.0), 2)
    e45 = round(cat_debits.get("COMISION_POS", 0.0), 2)
    e46 = round(cat_debits.get("COMISION_OTRA", 0.0), 2)
    e47 = round(e42 + e43 + e44 + e45 + e46, 2)
    e48 = round(col_totals["B"], 2)
    e49 = round(cat_debits.get("IGTF_IMPUESTO", 0.0), 2)
    e50 = round(col_totals["D"], 2)
    e51 = round(e47 + e48 + e49, 2)
    e52 = round(e51 + e50, 2)
    e53 = round(cat_debits.get("OTROS_EGRESOS", 0.0), 2)
    e54 = round(e49 + e53, 2)
    sheet2_vals.update(
        {
            "E42": e42,
            "E43": e43,
            "E44": e44,
            "E45": e45,
            "E46": e46,
            "E47": e47,
            "E48": e48,
            "E49": e49,
            "E50": e50,
            "E51": e51,
            "E52": e52,
            "E53": e53,
            "E54": e54,
        }
    )

    otros_txs = [tx for tx in txs if tx.category_code == "OTROS_EGRESOS"]
    otros_total = round(
        sum(
            float(abs(tx.debit) if tx.movement_type == "ND" else abs(tx.credit))
            for tx in otros_txs
        ),
        2,
    )
    sheet3_vals: dict[str, str | int | float] = {
        "F4": len(otros_txs),
        "I4": round(sum(float(tx.debit) for tx in otros_txs), 2) if otros_txs else 0,
        "I5": e53,
    }
    if otros_txs:
        sheet3_vals["F5"] = 0
        for idx, tx in enumerate(otros_txs):
            row_idx = 8 + idx
            amount_val = round(
                float(abs(tx.debit) if tx.movement_type == "ND" else abs(tx.credit)),
                2,
            )
            sheet3_vals[f"H{row_idx}"] = tx.category_code
            sheet3_vals[f"I{row_idx}"] = amount_val

    total_row = (7 + len(otros_txs) + 1) if otros_txs else 9
    sheet3_vals[f"G{total_row}"] = otros_total
    if otros_txs:
        sheet3_vals[f"H{total_row}"] = len(otros_txs)
    sheet3_vals[f"I{total_row}"] = otros_total

    return {
        SHEET_MOVIMIENTOS: sheet1_vals,
        SHEET_CONCILIACION: sheet2_vals,
        SHEET_OTROS_EGRESOS: sheet3_vals,
    }


def _populate_xlsx_cached_values(
    xlsx_bytes: bytes,
    statement: ParsedStatement | None,
    end_row: int,
) -> bytes:
    """Inject cached <v> values into OOXML worksheet XMLs while preserving <f> formulas."""
    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns_pkg_rel = "http://schemas.openxmlformats.org/package/2006/relationships"

    ET.register_namespace("", ns_main)
    ET.register_namespace("r", ns_rel)
    ET.register_namespace("mc", "http://schemas.openxmlformats.org/markup-compatibility/2006")
    ET.register_namespace("x14ac", "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac")
    ET.register_namespace("xr", "http://schemas.microsoft.com/office/spreadsheetml/2014/revision")
    ET.register_namespace("xr2", "http://schemas.microsoft.com/office/spreadsheetml/2015/revision2")
    ET.register_namespace("xr3", "http://schemas.microsoft.com/office/spreadsheetml/2016/revision3")

    cached_by_sheet = _compute_cached_values_map(statement, end_row)

    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zin:
        wb_root = ET.fromstring(zin.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zin.read("xl/_rels/workbook.xml.rels"))
        rel_targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in rels_root.findall(f"{{{ns_pkg_rel}}}Relationship")
        }

        path_to_sheet: dict[str, str] = {}
        for sheet_el in wb_root.findall(f".//{{{ns_main}}}sheet"):
            rid = sheet_el.get(f"{{{ns_rel}}}id")
            sheet_name = sheet_el.get("name", "")
            if rid and rid in rel_targets and sheet_name in cached_by_sheet:
                target = rel_targets[rid].lstrip("/")
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                path_to_sheet[target] = sheet_name

        out_buf = io.BytesIO()
        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                raw_data = zin.read(item.filename)
                if item.filename in path_to_sheet:
                    sheet_name = path_to_sheet[item.filename]
                    sheet_values = cached_by_sheet[sheet_name]
                    ws_root = ET.fromstring(raw_data)
                    f_tag = f"{{{ns_main}}}f"
                    v_tag = f"{{{ns_main}}}v"
                    for cell_el in ws_root.findall(f".//{{{ns_main}}}c"):
                        coord = cell_el.get("r")
                        if not coord or coord not in sheet_values:
                            continue
                        f_el = cell_el.find(f_tag)
                        if f_el is None:
                            continue

                        for existing_v in cell_el.findall(v_tag):
                            cell_el.remove(existing_v)

                        val = sheet_values[coord]
                        v_el = ET.Element(v_tag)
                        if isinstance(val, str):
                            cell_el.set("t", "str")
                            v_el.text = val
                        else:
                            cell_el.attrib.pop("t", None)
                            v_el.text = _format_cached_number(val)

                        f_idx = list(cell_el).index(f_el)
                        cell_el.insert(f_idx + 1, v_el)

                    raw_data = ET.tostring(ws_root, encoding="utf-8", xml_declaration=True)
                zout.writestr(item, raw_data)

    return out_buf.getvalue()


def sync_master_template(template_path: Path = DEFAULT_TEMPLATE_PATH) -> None:
    """Update the master Excel template in-place with the clean 4-sheet layout."""
    resolved = Path(template_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Excel template not found: {resolved}")

    wb = openpyxl.load_workbook(resolved)
    _migrate_template_workbook(wb)
    _neutralize_master_headers(wb)
    _configure_workbook_calculation(wb)
    ws3, ws4 = _prepare_extra_sheets(wb)
    _populate_otros_egresos_sheet(ws3, None, TEMPLATE_LAST_ROW)
    _populate_guia_uso_sheet(ws4, None)
    output = io.BytesIO()
    wb.save(output)
    resolved.write_bytes(
        _populate_xlsx_cached_values(output.getvalue(), None, TEMPLATE_LAST_ROW)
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
    ws2 = wb[SHEET_CONCILIACION]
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

    if ws1.print_area and old_end in str(ws1.print_area):
        range_only = str(ws1.print_area).split("!")[-1]
        ws1.print_area = range_only.replace(old_end, new_end)


def export_statement_to_excel(
    statement: ParsedStatement,
    template_path: str | Path | None = None,
) -> bytes:
    """Populate the Excel template with parsed transactions and return .xlsx bytes."""
    resolved_template = Path(template_path) if template_path is not None else DEFAULT_TEMPLATE_PATH
    if not resolved_template.exists():
        raise FileNotFoundError(f"Excel template not found: {resolved_template}")

    wb = openpyxl.load_workbook(resolved_template)
    ws1, ws2 = _migrate_template_workbook(wb)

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
    company_header = (
        f"{statement.company_name} ({statement.rif})"
        if statement.rif
        else statement.company_name
    )
    ws1.oddHeader.left.text = f"{company_header} - Movimientos Diarios ({statement.bank_code})"
    ws2.oddHeader.left.text = (
        f"{company_header} - Cuadro de Conciliacion Fiscal ({statement.bank_code})"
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

    ws3, ws4 = _prepare_extra_sheets(wb)
    _populate_otros_egresos_sheet(ws3, statement, end_row)
    _populate_guia_uso_sheet(ws4, statement)
    _configure_workbook_calculation(wb)

    output = io.BytesIO()
    wb.save(output)
    return _populate_xlsx_cached_values(output.getvalue(), statement, end_row)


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
