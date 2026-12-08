"""End-to-end tests for multi-bank PDF parsing, Excel export, and API layer."""

from __future__ import annotations

import datetime
import functools
import io
import sys
import unittest
from collections import Counter
from pathlib import Path
from typing import Any

import openpyxl

BACK_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACK_DIR.parent
SAMPLES_DIR = REPO_ROOT / "samples"
BDV_PDF = (
    SAMPLES_DIR / "estado-de-cuenta-BDV.pdf"
    if (SAMPLES_DIR / "estado-de-cuenta-BDV.pdf").exists()
    else SAMPLES_DIR / "2026-11-19-EstadoDeCuenta.pdf  OCTUBRE CYBER.pdf"
)
BDT_PDF = (
    SAMPLES_DIR / "estado-de-cuenta-BDT.pdf"
    if (SAMPLES_DIR / "estado-de-cuenta-BDT.pdf").exists()
    else SAMPLES_DIR / "OCTUBRE 2026  BICENTENARIO CYBER.pdf"
)
BANCAMIGA_PDF = SAMPLES_DIR / "estado-de-cuenta-BANCAMIGA.pdf"

if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))


@functools.lru_cache(maxsize=8)
def _parse_cached_sample_raw(pdf_path: Path) -> Any:
    from app.parsers import parse_statement_pdf

    return parse_statement_pdf(pdf_path)


def _parse_cached_sample(pdf_path: Path) -> Any:
    return _parse_cached_sample_raw(pdf_path).model_copy(deep=True)


class TestMultibankPipeline(unittest.TestCase):
    """Integration tests covering bank detection, parsers, Excel exporter, and API."""

    def test_bank_detector_bdv_and_bdt(self) -> None:
        from app.parsers import detect_bank
        from app.parsers.base import detect_bank_from_text

        bdv_code, bdv_name, bdv_sudeban = detect_bank_from_text(
            "BANCO DE VENEZUELA BDVenlinea empresas Cuenta 0102****7885"
        )
        self.assertEqual((bdv_code, bdv_sudeban), ("BDV", "0102"))
        self.assertIn("Venezuela", bdv_name)

        bdt_code, bdt_name, bdt_sudeban = detect_bank_from_text(
            "Banco Digital de los Trabajadores Cuenta 0175-****-**-*****4041"
        )
        self.assertEqual((bdt_code, bdt_sudeban), ("BDT", "0175"))
        self.assertTrue("Trabajadores" in bdt_name or "Bicentenario" in bdt_name)

        # Verify PDF auto-detection on real sample statements
        self.assertTrue(BDV_PDF.exists(), f"Missing sample PDF: {BDV_PDF}")
        self.assertTrue(BDT_PDF.exists(), f"Missing sample PDF: {BDT_PDF}")
        self.assertTrue(BANCAMIGA_PDF.exists(), f"Missing sample PDF: {BANCAMIGA_PDF}")
        detected_bdv = detect_bank(BDV_PDF)
        detected_bdt = detect_bank(BDT_PDF)
        detected_bancamiga = detect_bank(BANCAMIGA_PDF)
        self.assertEqual(detected_bdv[0], "BDV")
        self.assertEqual(detected_bdt[0], "BDT")
        self.assertEqual(detected_bancamiga, ("BANCAMIGA", "Bancamiga", "0172"))

        for sample_text in (
            "Cuenta 0172-****-**-*****7866",
            "Visitanos en www.bancamiga.com",
            "Centro de Atencion (0500)-TUBANCA",
        ):
            self.assertEqual(
                detect_bank_from_text(sample_text),
                ("BANCAMIGA", "Bancamiga", "0172"),
            )

    def test_bdv_real_pdf_extraction(self) -> None:
        statement = _parse_cached_sample(BDV_PDF)
        self.assertEqual(statement.bank_code, "BDV")
        self.assertEqual(statement.sudeban_code, "0102")
        self.assertEqual(len(statement.transactions), 603)

        self.assertFalse(hasattr(statement, "initial_balance"))
        self.assertFalse(hasattr(statement, "final_balance"))
        self.assertFalse(hasattr(statement.totals, "initial_balance"))
        self.assertFalse(hasattr(statement.totals, "final_balance"))
        self.assertFalse(hasattr(statement.transactions[0], "balance"))
        self.assertGreater(statement.totals.otros_egresos, 0)
        self.assertEqual(
            statement.totals.total_columna_h,
            round(statement.totals.igtf_impuesto + statement.totals.otros_egresos, 2),
        )
        self.assertAlmostEqual(statement.totals.total_debits, 524604.09, places=2)
        self.assertAlmostEqual(statement.totals.total_credits, 520129.07, places=2)

        first_tx = statement.transactions[0]
        self.assertEqual(first_tx.row_index, 1)
        self.assertEqual(first_tx.excel_row, 8)
        self.assertIsInstance(first_tx.tx_date, datetime.date)
        self.assertIsInstance(first_tx.reference, str)

        refs_13 = [tx.reference for tx in statement.transactions if len(tx.reference) == 13]
        self.assertGreater(len(refs_13), 500)
        for tx in statement.transactions:
            self.assertTrue(tx.description.strip())
            self.assertNotIn("Pagina ", tx.description)

    def test_bdt_real_pdf_extraction(self) -> None:
        from app.parsers import classify_transaction

        statement = _parse_cached_sample(BDT_PDF)
        self.assertEqual(statement.bank_code, "BDT")
        self.assertEqual(statement.sudeban_code, "0175")
        self.assertEqual(statement.company_name, "CYBER BROTHER 3000 C.A.")
        self.assertEqual(statement.account_number, "0175-****-**-*****4041")
        self.assertEqual(len(statement.transactions), 230)
        self.assertEqual(statement.totals.debits_count, 154)
        self.assertEqual(statement.totals.credits_count, 76)

        self.assertFalse(hasattr(statement, "initial_balance"))
        self.assertFalse(hasattr(statement, "final_balance"))
        self.assertFalse(hasattr(statement.transactions[0], "balance"))
        self.assertGreater(statement.totals.otros_egresos, 0)
        self.assertEqual(
            statement.totals.total_columna_h,
            round(statement.totals.igtf_impuesto + statement.totals.otros_egresos, 2),
        )
        self.assertAlmostEqual(statement.totals.total_debits, 815401.88, places=2)
        self.assertAlmostEqual(statement.totals.total_credits, 820227.86, places=2)

        # Last 4 transactions on page 7 have no reference number
        last_four = statement.transactions[-4:]
        for tx in last_four:
            self.assertEqual(tx.reference, "")

        # Homonymous CR. INM. must classify differently by NC vs ND
        cat_nc, rev_nc, _ = classify_transaction("CR. INM. 0102 PAGO RECIBIDO", "NC", "BDT")
        cat_nd, rev_nd, _ = classify_transaction("CR. INM. 0102 PAGO ENVIADO", "ND", "BDT")
        self.assertEqual(cat_nc, "PAGO_MOVIL")
        self.assertFalse(rev_nc)
        self.assertEqual(cat_nd, "OTROS_EGRESOS")
        self.assertTrue(rev_nd)

    def test_bancamiga_real_pdf_extraction(self) -> None:
        statement = _parse_cached_sample(BANCAMIGA_PDF)
        self.assertEqual(statement.bank_code, "BANCAMIGA")
        self.assertEqual(statement.bank_name, "Bancamiga")
        self.assertEqual(statement.sudeban_code, "0172")
        self.assertEqual(statement.company_name, "ESPACIO ORB C.A.")
        self.assertEqual(statement.rif, "")
        self.assertEqual(statement.account_number, "0172-****-**-*****7866")
        self.assertEqual(statement.period_label, "NOVIEMBRE 2026")

        self.assertEqual(len(statement.transactions), 86)
        self.assertEqual(statement.totals.debits_count, 80)
        self.assertEqual(statement.totals.credits_count, 6)
        self.assertEqual(statement.reported_transactions_count, 86)

        self.assertEqual(statement.reported_total_debits, 2246116.71)
        self.assertEqual(statement.totals.total_debits, 2246116.71)
        self.assertEqual(statement.reported_total_credits, 2254006.98)
        self.assertEqual(statement.totals.total_credits, 2254006.98)
        self.assertEqual(
            round(53.00 + statement.totals.total_credits - statement.totals.total_debits, 2),
            7943.27,
        )

        self.assertFalse(hasattr(statement, "initial_balance"))
        self.assertFalse(hasattr(statement, "final_balance"))
        self.assertFalse(hasattr(statement.totals, "initial_balance"))
        self.assertFalse(hasattr(statement.totals, "final_balance"))
        self.assertFalse(hasattr(statement.transactions[0], "balance"))

        forbidden_markers = (
            "En Bancamiga Hacemos Equipo",
            "Número de Paginas",
            "Resumen",
            "Saldo Final",
        )
        for tx in statement.transactions:
            self.assertTrue(tx.description.strip())
            for marker in forbidden_markers:
                self.assertNotIn(marker, tx.description)

        self.assertEqual(statement.totals.subtotal_comisiones_bancarias, 6474.31)
        self.assertEqual(statement.totals.mto_cta, 13948.00)
        self.assertEqual(statement.totals.igtf_impuesto, 0.0)
        self.assertEqual(statement.totals.ret_islr, 90.30)
        self.assertEqual(statement.totals.otros_egresos, 2225604.10)
        self.assertEqual(statement.totals.total_columna_h, 2225604.10)
        self.assertEqual(statement.totals.total_gastos_deducibles, 20422.31)
        self.assertEqual(statement.totals.total_cargos_bancarios_fiscales, 20512.61)

    def test_excel_exporter_both_banks(self) -> None:
        from app.exporters.excel_exporter import export_statement_to_excel, save_statement_excel

        cases = [
            (
                BDV_PDF,
                SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BDV_OCT2026.xlsx",
            ),
            (
                BDT_PDF,
                SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BDT_OCT2026.xlsx",
            ),
            (
                BANCAMIGA_PDF,
                SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BANCAMIGA_NOV2026.xlsx",
            ),
        ]

        for pdf_path, out_xlsx in cases:
            statement = _parse_cached_sample(pdf_path)
            xlsx_bytes = export_statement_to_excel(statement)
            self.assertGreater(len(xlsx_bytes), 10000)

            saved_path = save_statement_excel(statement, out_xlsx)
            self.assertTrue(saved_path.exists())

            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
            self.assertEqual(
                wb.sheetnames,
                [
                    "1_Movimientos_Diarios",
                    "2_Conciliacion_Fiscal",
                    "3_Otros_Egresos",
                    "4_Guia_Uso_Diario",
                ],
            )

            ws1 = wb["1_Movimientos_Diarios"]
            ws2 = wb["2_Conciliacion_Fiscal"]

            self.assertIn(statement.sudeban_code, str(ws1["A1"].value))
            self.assertIn(statement.company_name, str(ws1["A2"].value))
            self.assertIn(statement.bank_name, str(ws1["A3"].value))
            self.assertIn(statement.bank_code, str(ws1["D7"].value))
            self.assertIn(statement.sudeban_code, str(ws2["A1"].value))
            self.assertIn(statement.company_name, str(ws2["A2"].value))
            self.assertIn("SMALL(", str(ws2["A9"].value))
            self.assertIn("COUNTIF(", str(ws2["A9"].value))
            self.assertNotIn("AGGREGATE(", str(ws2["A9"].value))

            self.assertEqual(ws1.max_column, 9)
            self.assertIsNone(ws1["C4"].value)
            self.assertEqual(ws1["H7"].value, "Categoria Manual (Opcional)")
            self.assertEqual(ws1["I7"].value, "[AUTO] Categoria Contable")
            self.assertEqual(ws2["E7"].value, "CREDITO / PAGO MOVIL Y TRANSF. BS.")

            self.assertEqual(ws2.max_column, 9)
            self.assertEqual(ws2["I7"].value, "MOVIMIENTO NETO DEL DIA BS.")
            self.assertIsNone(ws2["D4"].value)
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws2["B8"].value))
            self.assertIn("COMISION_PM_BDV", str(ws2["E43"].value))
            self.assertIn("IGTF_IMPUESTO", str(ws2["A49"].value))
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws2["E49"].value))
            self.assertIn("OTROS_EGRESOS", str(ws2["A53"].value))
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws2["E53"].value))
            self.assertEqual(ws2["E54"].value, "=E49+E53")

            first_tx = statement.transactions[0]
            self.assertEqual(ws1["A8"].value, 1)
            self.assertIsInstance(ws1["B8"].value, datetime.date)
            self.assertEqual(ws1["B8"].number_format, "DD/MM/YYYY")
            self.assertEqual(ws1["C8"].number_format, "@")
            self.assertEqual(ws1["C8"].value, str(first_tx.reference or ""))
            self.assertIsNone(ws1["H8"].value)
            self.assertEqual(
                ws1["I8"].value,
                f'=IF(LEN(TRIM(H8))>0,TRIM(H8),"{first_tx.category_code}")',
            )

            # Verify amber highlight on every needs_review row and no amber fill on clean rows
            review_checked = 0
            clean_checked = 0
            for tx in statement.transactions:
                row_num = 7 + tx.row_index
                fill_rgb = str(ws1.cell(row_num, 8).fill.start_color.rgb or "")
                if tx.needs_review:
                    self.assertTrue(fill_rgb.endswith("FEF3C7"), f"Row {row_num} expected FEF3C7, got {fill_rgb}")
                    review_checked += 1
                else:
                    self.assertFalse(fill_rgb.endswith("FEF3C7"), f"Row {row_num} unexpectedly amber")
                    clean_checked += 1
            self.assertEqual(review_checked, len(statement.alerts))
            self.assertGreater(review_checked, 0)
            self.assertGreater(clean_checked, 0)

            # Verify cleared blank rows after last transaction up to 657
            last_used = 7 + len(statement.transactions)
            if last_used < 657:
                blank_row = last_used + 1
                for col in range(2, 9):
                    self.assertIsNone(ws1.cell(blank_row, col).value)
                self.assertEqual(
                    ws1.cell(blank_row, 9).value,
                    f'=IF(AND(ISBLANK(B{blank_row}),ISBLANK(D{blank_row}),N(F{blank_row})=0,N(G{blank_row})=0),"",IF(LEN(TRIM(H{blank_row}))>0,TRIM(H{blank_row}),""))',
                )

    def test_excel_exporter_extends_beyond_650_rows(self) -> None:
        from app.exporters.excel_exporter import export_statement_to_excel
        from app.schemas.statement import NormalizedTransaction, ParsedStatement

        txs = [
            NormalizedTransaction(
                row_index=i,
                excel_row=7 + i,
                tx_date=datetime.date(2026, 10, 1 + (i % 28)),
                reference=f"{i:013d}",
                description=f"PAGOMOVIL OTROS BANCOS {i}",
                movement_type="NC",
                debit=0.0,
                credit=10.0,
                category_code="PAGO_MOVIL",
                needs_review=False,
            )
            for i in range(1, 661)
        ]
        statement = ParsedStatement(
            bank_code="BDV",
            bank_name="Banco de Venezuela",
            sudeban_code="0102",
            company_name="TEST EMPRESA C.A.",
            rif="J-123456789",
            account_number="0102****0001",
            period_label="01/10/2026 - 31/10/2026",
            transactions=txs,
        )
        xlsx_bytes = export_statement_to_excel(statement)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
        ws1 = wb["1_Movimientos_Diarios"]
        ws2 = wb["2_Conciliacion_Fiscal"]

        self.assertEqual(ws1.max_column, 9)
        self.assertEqual(ws2.max_column, 9)
        self.assertIn("667", str(ws1["E4"].value))
        self.assertIn("667", str(ws1["G4"].value))
        self.assertIn("667", str(ws1["I4"].value))
        self.assertIn("667", str(ws2["A8"].value))
        self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$667", str(ws2["E53"].value))
        self.assertEqual(ws1["A667"].value, 660)
        self.assertIsNone(ws1["H667"].value)
        self.assertEqual(ws1["I667"].value, '=IF(LEN(TRIM(H667))>0,TRIM(H667),"PAGO_MOVIL")')

        self.assertEqual(
            wb.sheetnames,
            [
                "1_Movimientos_Diarios",
                "2_Conciliacion_Fiscal",
                "3_Otros_Egresos",
                "4_Guia_Uso_Diario",
            ],
        )
        ws3 = wb["3_Otros_Egresos"]
        self.assertEqual(ws3["C4"].value, 0)
        self.assertEqual(
            ws3["F4"].value,
            '=COUNTIF(\'1_Movimientos_Diarios\'!$I$8:$I$667,"OTROS_EGRESOS")',
        )
        self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$667", str(ws3["I4"].value))
        self.assertEqual(ws3["F5"].value, 0)
        self.assertEqual(ws3["G5"].value, "Control Conciliacion Fiscal (Fila 53 Bs.):")
        self.assertEqual(ws3["I5"].value, "='2_Conciliacion_Fiscal'!E53")
        self.assertIn("Sin movimientos clasificados inicialmente como OTROS_EGRESOS", str(ws3["A8"].value))
        self.assertEqual(ws3["G8"].value, 0.0)
        self.assertEqual(ws3["H8"].value, "SIN_PENDIENTES")
        self.assertEqual(ws3["I8"].value, 0.0)
        self.assertEqual(ws3["A9"].value, "TOTAL OTROS EGRESOS EXPORTADOS")
        self.assertEqual(ws3["G9"].value, "=SUM(G8:G8)")
        self.assertEqual(ws3["H9"].value, 0)
        self.assertEqual(ws3["I9"].value, "=SUM(I8:I8)")

    def test_bancamiga_excel_exporter_and_reconciliation(self) -> None:
        from app.exporters.excel_exporter import export_statement_to_excel, save_statement_excel

        statement = _parse_cached_sample(BANCAMIGA_PDF)
        out_xlsx = SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BANCAMIGA_NOV2026.xlsx"
        xlsx_bytes = export_statement_to_excel(statement)
        saved_path = save_statement_excel(statement, out_xlsx)
        self.assertTrue(saved_path.exists())
        self.assertGreater(saved_path.stat().st_size, 10000)

        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
        self.assertEqual(
            wb.sheetnames,
            [
                "1_Movimientos_Diarios",
                "2_Conciliacion_Fiscal",
                "3_Otros_Egresos",
                "4_Guia_Uso_Diario",
            ],
        )

        ws1 = wb["1_Movimientos_Diarios"]
        ws2 = wb["2_Conciliacion_Fiscal"]

        self.assertIn("0172", str(ws1["A1"].value))
        self.assertIn("ESPACIO ORB C.A.", str(ws1["A2"].value))
        self.assertIn("NOVIEMBRE 2026", str(ws1["A2"].value))
        self.assertIn("Bancamiga", str(ws1["A3"].value))
        self.assertIn("BANCAMIGA", str(ws1["D7"].value))
        self.assertIn("0172", str(ws2["A1"].value))
        self.assertIn("ESPACIO ORB C.A.", str(ws2["A2"].value))

        # Daily SMALL/COUNTIF filter formulas intact
        self.assertIn("MIN(", str(ws2["A8"].value))
        for r_day in range(9, 39):
            formula = str(ws2[f"A{r_day}"].value)
            self.assertIn("SMALL(", formula)
            self.assertIn("COUNTIF(", formula)

        # SUMIFS formulas in Cuadro de Conciliacion Fiscal intact referencing '1_Movimientos_Diarios'!$I$8:$I$657
        for col_letter in ("B", "C", "D", "E", "F", "G", "H"):
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws2[f"{col_letter}8"].value))
            self.assertEqual(ws2[f"{col_letter}39"].value, f"=SUM({col_letter}8:{col_letter}38)")
        for cat_row, expected_cat in (
            (42, "COMISION_PM_OTROS"),
            (43, "COMISION_PM_BDV"),
            (44, "COMISION_TRANSF"),
            (45, "COMISION_POS"),
            (46, "COMISION_OTRA"),
            (49, "IGTF_IMPUESTO"),
            (53, "OTROS_EGRESOS"),
        ):
            self.assertIn(expected_cat, str(ws2[f"A{cat_row}"].value))
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws2[f"E{cat_row}"].value))
            self.assertIn(f'"{expected_cat}"', str(ws2[f"E{cat_row}"].value))
        self.assertEqual(ws2["E47"].value, "=SUM(E42:E46)")
        self.assertEqual(ws2["E48"].value, "=B39")
        self.assertEqual(ws2["E50"].value, "=D39")
        self.assertEqual(ws2["E51"].value, "=E47+E48+E49")
        self.assertEqual(ws2["E52"].value, "=E51+E50")
        self.assertEqual(ws2["E54"].value, "=E49+E53")

        # Amber #FEF3C7 fill on all 38 needs_review=True rows and clean fill on needs_review=False
        review_count = 0
        clean_count = 0
        category_sums: dict[str, float] = {k: 0.0 for k in statement.totals.by_category}
        sum_col_f = 0.0
        sum_col_g = 0.0
        for row_num in range(8, 94):
            tx = statement.transactions[row_num - 8]
            debit_val = float(ws1.cell(row_num, 6).value or 0.0)
            credit_val = float(ws1.cell(row_num, 7).value or 0.0)
            sum_col_f += debit_val
            sum_col_g += credit_val

            col_i_formula = str(ws1.cell(row_num, 9).value)
            self.assertEqual(
                col_i_formula,
                f'=IF(LEN(TRIM(H{row_num}))>0,TRIM(H{row_num}),"{tx.category_code}")',
            )
            self.assertIsNone(ws1.cell(row_num, 8).value)
            fill_rgb = str(ws1.cell(row_num, 8).fill.start_color.rgb or "")
            if tx.needs_review:
                self.assertTrue(fill_rgb.endswith("FEF3C7"))
                review_count += 1
            else:
                self.assertFalse(fill_rgb.endswith("FEF3C7"))
                clean_count += 1

            amount = credit_val if ws1.cell(row_num, 5).value == "NC" else debit_val
            category_sums[tx.category_code] += amount

        self.assertEqual(review_count, 38)
        self.assertEqual(clean_count, 48)

        # Rows 94..657 cleared
        for r in range(94, 658):
            for col in range(2, 9):
                self.assertIsNone(ws1.cell(r, col).value)

        # Exact arithmetic reconciliation between Hoja 1 F/G/I and Cuadro de Conciliacion Fiscal categories
        self.assertEqual(round(sum_col_f, 2), 2246116.71)
        self.assertEqual(round(sum_col_g, 2), 2254006.98)
        rounded_sheet_cats = {k: round(v, 2) for k, v in category_sums.items()}
        self.assertEqual(rounded_sheet_cats, statement.totals.by_category)
        col_h_conciliacion = round(
            rounded_sheet_cats["IGTF_IMPUESTO"] + rounded_sheet_cats["OTROS_EGRESOS"],
            2,
        )
        self.assertEqual(col_h_conciliacion, 2225604.10)

    def test_router_and_app_import_safe(self) -> None:
        from app import main as app_main
        from app.routers import statements as statements_router

        self.assertTrue(hasattr(statements_router, "FASTAPI_AVAILABLE"))
        self.assertTrue(hasattr(app_main, "health_check"))
        health = app_main.health_check()
        self.assertEqual(health["status"], "ok")

        hydrated_bancamiga = statements_router._hydrate_statement_row({"bank_code": "BANCAMIGA"})
        self.assertEqual(hydrated_bancamiga["bank_name"], "Bancamiga")
        self.assertEqual(hydrated_bancamiga["sudeban_code"], "0172")

    def test_classifier_accent_and_whitespace_normalization(self) -> None:
        from app.parsers import classify_transaction, normalize_description

        self.assertEqual(normalize_description("  Pago   Móvil \n BDV "), "PAGO MOVIL BDV")
        self.assertEqual(
            classify_transaction("PAGO MÓVIL RECIBIDO", "NC", "BDV"),
            ("PAGO_MOVIL", False, None),
        )
        self.assertEqual(
            classify_transaction("COMISIÓN POS LOTE 12", "ND", "BDT"),
            ("COMISION_POS", False, None),
        )
        self.assertEqual(
            classify_transaction("RETENCIÓN IMPUESTO INTERESES", "ND", "BDV"),
            ("RET_ISLR", False, None),
        )
        self.assertEqual(
            classify_transaction("COMISIÓN PAGO MÓVIL BDV", "ND", "BDV"),
            ("COMISION_PM_BDV", False, None),
        )
        self.assertEqual(
            classify_transaction("CRÉDITO INMEDIATO 0134", "NC", "BANCAMIGA"),
            ("PAGO_MOVIL", False, None),
        )
        self.assertEqual(
            classify_transaction("POS T/M LOTE 001", "NC", "BDT"),
            ("LIQ_POS", False, None),
        )

        # Unregistered bank or bank_code=None never matches universal rules
        for bank_code in ("BANESCO", None):
            for nc_desc in ("CRÉDITO INMEDIATO 0134", "LIQUIDACIÓN POS 001"):
                cat, rev, reason = classify_transaction(nc_desc, "NC", bank_code)
                self.assertEqual(cat, "OTROS_CREDITOS")
                self.assertTrue(rev)
                self.assertTrue(reason)
            for nd_desc in ("MANTENIMIENTO DE CUENTA", "IGTF LEY"):
                cat, rev, reason = classify_transaction(nd_desc, "ND", bank_code)
                self.assertEqual(cat, "OTROS_EGRESOS")
                self.assertTrue(rev)
                self.assertTrue(reason)

    def test_classifier_bank_specific_dispatch_and_isolation(self) -> None:
        from app.parsers import BANK_RULES, UNIVERSAL_RULES, classify_transaction

        self.assertIn("BDV", BANK_RULES)
        self.assertIn("BDT", BANK_RULES)
        self.assertIn("BANCAMIGA", BANK_RULES)
        self.assertEqual(UNIVERSAL_RULES, {"NC": (), "ND": ()})

        bank_isolated_cases = [
            # BDV-only
            ("BDV", "PAGO RECIBIDO OTROS BANCOS 0134", "NC", "PAGO_MOVIL", ("BDT", "BANCAMIGA", "BANESCO", None)),
            ("BDV", "PAGOMOVILBDV 0105", "ND", "COMISION_PM_OTROS", ("BDT", "BANCAMIGA", "BANESCO", None)),
            ("BDV", "COBRO COMISION PAG MOVIL BDV", "ND", "COMISION_PM_BDV", ("BDT", "BANCAMIGA", "BANESCO", None)),
            ("BDV", "COM PAGO OTR BCOS 0134", "ND", "COMISION_TRANSF", ("BDT", "BANCAMIGA", "BANESCO", None)),
            ("BDV", "COM MANTENIMIENTO DE CUENTA", "ND", "MTO_CTA", ("BDT", "BANESCO", None)),
            # BDT-only
            ("BDT", "CR. INM. 0102 PAGO", "NC", "PAGO_MOVIL", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "COM.VDG S7B", "ND", "COMISION_PM_OTROS", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "COM. CR. INM. 0102", "ND", "COMISION_TRANSF", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "INTERESES LIQUIDACION", "NC", "ABONO_INT", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "PAGO/INT :260915-260930", "NC", "ABONO_INT", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "MANT AFIL CANAL VIRT SEP26", "ND", "MTO_CTA", ("BDV", "BANCAMIGA", "BANESCO", None)),
            ("BDT", "COM POS ABO. MAE123", "ND", "COMISION_POS", ("BDV", "BANCAMIGA", "BANESCO", None)),
            # Bancamiga-only
            ("BANCAMIGA", "Impuesto Sobre la Renta", "ND", "RET_ISLR", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "Pago de intereses", "NC", "ABONO_INT", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "NC pago de proveedores otros bancos", "NC", "PAGO_MOVIL", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "NC Credito Inmediato", "NC", "PAGO_MOVIL", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "Comision Fallida P2P", "ND", "COMISION_PM_OTROS", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "Envio de SMS", "ND", "MTO_CTA", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "Emision Estado de Cuenta", "ND", "MTO_CTA", ("BDV", "BDT", "BANESCO", None)),
            ("BANCAMIGA", "MANTENIMIENTO DE CUENTA", "ND", "MTO_CTA", ("BDV", "BDT", "BANESCO", None)),
        ]
        for owner_bank, desc, mov_type, expected_cat, other_banks in bank_isolated_cases:
            for code in (owner_bank, f" {owner_bank.lower()} "):
                self.assertEqual(
                    classify_transaction(desc, mov_type, code),
                    (expected_cat, False, None),
                )
            default_cat = "OTROS_CREDITOS" if mov_type == "NC" else "OTROS_EGRESOS"
            for other_bank in other_banks:
                cat, needs_review, reason = classify_transaction(desc, mov_type, other_bank)
                self.assertEqual(cat, default_cat, f"{desc} leaked to {cat} on {other_bank}")
                self.assertTrue(needs_review, f"{desc} not flagged for review on {other_bank}")
                self.assertTrue(reason)

        # Explicitly uncategorized egresos must trigger review in Columna H
        for bank_code, desc in (
            ("BDV", "PAGO FOSPUCA"),
            ("BDV", "PAGO IMPUESTOS INTERNET"),
            ("BDT", "N/D POS MAESTRO 123"),
        ):
            cat, rev, reason = classify_transaction(desc, "ND", bank_code)
            self.assertEqual(cat, "OTROS_EGRESOS")
            self.assertTrue(rev)
            self.assertTrue(reason)

        unknown_cat, unknown_rev, unknown_reason = classify_transaction(
            "CARGO DESCONOCIDO", "ND", "BANESCO"
        )
        self.assertEqual(unknown_cat, "OTROS_EGRESOS")
        self.assertTrue(unknown_rev)
        self.assertTrue(unknown_reason)

    def test_real_samples_exact_category_distribution_regression(self) -> None:
        bdv_statement = _parse_cached_sample(BDV_PDF)
        bdt_statement = _parse_cached_sample(BDT_PDF)
        bancamiga_statement = _parse_cached_sample(BANCAMIGA_PDF)

        bdv_counts = Counter(
            (tx.category_code, tx.needs_review) for tx in bdv_statement.transactions
        )
        bdt_counts = Counter(
            (tx.category_code, tx.needs_review) for tx in bdt_statement.transactions
        )
        bancamiga_counts = Counter(
            (tx.category_code, tx.needs_review) for tx in bancamiga_statement.transactions
        )

        self.assertEqual(
            dict(bdv_counts),
            {
                ("MTO_CTA", False): 1,
                ("ABONO_INT", False): 1,
                ("RET_ISLR", False): 1,
                ("PAGO_MOVIL", False): 273,
                ("COMISION_PM_OTROS", False): 132,
                ("COMISION_PM_BDV", False): 140,
                ("COMISION_TRANSF", False): 20,
                ("OTROS_EGRESOS", True): 35,
            },
        )
        self.assertEqual(len(bdv_statement.transactions), 603)
        self.assertEqual(len(bdv_statement.alerts), 35)

        self.assertEqual(
            dict(bdt_counts),
            {
                ("LIQ_POS", False): 66,
                ("COMISION_POS", False): 66,
                ("PAGO_MOVIL", False): 8,
                ("COMISION_PM_OTROS", False): 34,
                ("COMISION_TRANSF", False): 15,
                ("MTO_CTA", False): 2,
                ("ABONO_INT", False): 2,
                ("RET_ISLR", False): 1,
                ("COMISION_OTRA", False): 1,
                ("OTROS_EGRESOS", True): 35,
            },
        )
        self.assertEqual(len(bdt_statement.transactions), 230)
        self.assertEqual(len(bdt_statement.alerts), 35)

        self.assertEqual(
            dict(bancamiga_counts),
            {
                ("PAGO_MOVIL", False): 4,
                ("ABONO_INT", False): 2,
                ("COMISION_TRANSF", False): 30,
                ("COMISION_PM_OTROS", False): 3,
                ("MTO_CTA", False): 7,
                ("RET_ISLR", False): 2,
                ("OTROS_EGRESOS", True): 38,
            },
        )
        self.assertEqual(sum(bancamiga_counts.values()), 86)
        self.assertEqual(len(bancamiga_statement.alerts), 38)
        self.assertEqual(
            {tx.description for tx in bancamiga_statement.transactions if tx.needs_review},
            {
                "ND Transf. Terc. Mismo Banco P2C",
                "ND Transf. Terc. Mismo Banco Pago Movil",
                "ND Transf. Terc. Otros Bancos P2C",
                "ND Transf. Terc. Otros Bancos Pago Movil",
                "Recarga Digitel",
            },
        )

        for stmt in (bdv_statement, bdt_statement, bancamiga_statement):
            otros_txs = [
                tx
                for tx in stmt.transactions
                if tx.category_code in ("OTROS_EGRESOS", "OTROS_CREDITOS")
            ]
            for tx in otros_txs:
                self.assertTrue(tx.needs_review)
            self.assertEqual(len(stmt.alerts), len(otros_txs))

    def test_unsupported_bank_raises_value_error(self) -> None:
        from app.parsers import parse_statement_pdf
        from app.parsers.base import detect_bank_from_text

        self.assertEqual(
            detect_bank_from_text("BANESCO BANCO UNIVERSAL Cuenta 0134****9999"),
            ("BANESCO", "Banesco", "0134"),
        )
        with self.assertRaises(ValueError):
            detect_bank_from_text("Documento generico sin banco")
        with self.assertRaisesRegex(ValueError, "BANESCO"):
            parse_statement_pdf(BDV_PDF, bank_code="BANESCO")

    def test_mismatched_forced_bank_raises_value_error(self) -> None:
        from app.parsers import parse_statement_pdf

        with self.assertRaises(ValueError) as bdv_ctx:
            parse_statement_pdf(BDT_PDF, bank_code="BDV")
        self.assertIn("BDV", str(bdv_ctx.exception))
        self.assertIn("movimientos", str(bdv_ctx.exception))

        with self.assertRaises(ValueError) as bdt_ctx:
            parse_statement_pdf(BDV_PDF, bank_code="BDT")
        self.assertIn("BDT", str(bdt_ctx.exception))
        self.assertIn("movimientos", str(bdt_ctx.exception))

        with self.assertRaises(ValueError):
            parse_statement_pdf(BANCAMIGA_PDF, bank_code="BDT")
        with self.assertRaises(ValueError):
            parse_statement_pdf(BANCAMIGA_PDF, bank_code="BDV")
        with self.assertRaises(ValueError):
            parse_statement_pdf(BDT_PDF, bank_code="BANCAMIGA")

    def _assert_clean_workbook(self, wb: openpyxl.Workbook, check_legacy: bool = True) -> None:
        import re

        emoji_re = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B50\uFE0F\u200D]")
        legacy_markers = (
            "CYBER CAFE",
            "BDVenlinea",
            "DATOS_OCT2026",
            "1_Movimientos_Diarios_BDV",
            "2_Cuadro_Abuela",
            "Cuadro Abuela",
            "Cuadro de Abuela",
        )
        defined_name_legacy = ("1_Movimientos_Diarios_BDV", "2_Cuadro_Abuela")
        forbidden_xlfn = ("_xlfn.", "XLOOKUP(", "FILTER(", "UNIQUE(")

        for defn in wb.defined_names.values():
            attr = str(getattr(defn, "attr_text", "") or "")
            for marker in defined_name_legacy:
                self.assertNotIn(
                    marker.upper(),
                    attr.upper(),
                    f"Legacy sheet reference {marker} in workbook defined_name: {attr!r}",
                )

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for defn in ws.defined_names.values():
                attr = str(getattr(defn, "attr_text", "") or "")
                for marker in defined_name_legacy:
                    self.assertNotIn(
                        marker.upper(),
                        attr.upper(),
                        f"Legacy sheet reference {marker} in {sheet_name} defined_name: {attr!r}",
                    )
            print_area = str(ws.print_area or "")
            for marker in defined_name_legacy:
                self.assertNotIn(
                    marker.upper(),
                    print_area.upper(),
                    f"Legacy sheet reference {marker} in {sheet_name} print_area: {print_area!r}",
                )
            if check_legacy:
                for hf_attr in ("oddHeader", "oddFooter"):
                    hf = getattr(ws, hf_attr, None)
                    if hf is None:
                        continue
                    for slot in ("left", "center", "right"):
                        part = getattr(hf, slot, None)
                        text = str(getattr(part, "text", "") or "")
                        for marker in legacy_markers:
                            self.assertNotIn(
                                marker.upper(),
                                text.upper(),
                                f"Legacy marker {marker} in {sheet_name} {hf_attr}.{slot}: {text!r}",
                            )
            for row in ws.iter_rows():
                for cell in row:
                    val = cell.value
                    if not isinstance(val, str):
                        continue
                    self.assertIsNone(
                        emoji_re.search(val),
                        f"Emoji/symbol found in {sheet_name}!{cell.coordinate}: {val!r}",
                    )
                    if check_legacy:
                        for marker in legacy_markers:
                            self.assertNotIn(
                                marker.upper(),
                                val.upper(),
                                f"Legacy marker {marker} in {sheet_name}!{cell.coordinate}: {val!r}",
                            )
                    if val.startswith("="):
                        for fn_marker in forbidden_xlfn:
                            self.assertNotIn(
                                fn_marker.upper(),
                                val.upper(),
                                f"Incompatible formula {fn_marker} in {sheet_name}!{cell.coordinate}: {val!r}",
                            )

    def test_otros_egresos_and_guia_uso_across_all_banks(self) -> None:
        from app.exporters.excel_exporter import export_statement_to_excel

        for pdf_path in (BDV_PDF, BDT_PDF, BANCAMIGA_PDF):
            statement = _parse_cached_sample(pdf_path)
            xlsx_bytes = export_statement_to_excel(statement)
            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)

            self.assertEqual(
                wb.sheetnames,
                [
                    "1_Movimientos_Diarios",
                    "2_Conciliacion_Fiscal",
                    "3_Otros_Egresos",
                    "4_Guia_Uso_Diario",
                ],
            )
            self._assert_clean_workbook(wb, check_legacy=True)

            ws3 = wb["3_Otros_Egresos"]
            ws4 = wb["4_Guia_Uso_Diario"]
            otros_txs = [tx for tx in statement.transactions if tx.category_code == "OTROS_EGRESOS"]
            self.assertGreater(len(otros_txs), 0)

            self.assertIn(statement.bank_name.upper(), str(ws3["A1"].value))
            self.assertIn(statement.sudeban_code, str(ws3["A1"].value))
            self.assertIn(statement.company_name, str(ws3["A2"].value))
            self.assertIn(statement.account_number, str(ws3["A2"].value))
            self.assertIn(statement.period_label, str(ws3["A2"].value))
            self.assertEqual(ws3["C4"].value, len(otros_txs))
            self.assertEqual(
                ws3["F4"].value,
                '=COUNTIF(\'1_Movimientos_Diarios\'!$I$8:$I$657,"OTROS_EGRESOS")',
            )
            self.assertIn("'1_Movimientos_Diarios'!$I$8:$I$657", str(ws3["I4"].value))
            self.assertEqual(
                ws3["F5"].value,
                f'=COUNTIF(H8:H{7 + len(otros_txs)},"<>OTROS_EGRESOS")',
            )
            self.assertEqual(ws3["G5"].value, "Control Conciliacion Fiscal (Fila 53 Bs.):")
            self.assertEqual(ws3["I5"].value, "='2_Conciliacion_Fiscal'!E53")
            self.assertIn(statement.bank_code, str(ws3["E7"].value))
            self.assertEqual(ws3.freeze_panes, "A8")

            total_exported = 0.0
            for idx, tx in enumerate(otros_txs):
                r = 8 + idx
                src_row = 7 + tx.row_index
                self.assertEqual(ws3.cell(r, 1).value, idx + 1)
                self.assertEqual(ws3.cell(r, 2).value, src_row)
                self.assertIsInstance(ws3.cell(r, 3).value, datetime.date)
                self.assertEqual(ws3.cell(r, 3).number_format, "DD/MM/YYYY")
                self.assertEqual(ws3.cell(r, 4).value, str(tx.reference or ""))
                self.assertEqual(ws3.cell(r, 4).number_format, "@")
                self.assertEqual(ws3.cell(r, 5).value, tx.description)
                self.assertEqual(ws3.cell(r, 6).value, tx.movement_type)
                expected_amount = float(abs(tx.debit) if tx.movement_type == "ND" else abs(tx.credit))
                self.assertEqual(ws3.cell(r, 7).value, expected_amount)
                total_exported += expected_amount
                self.assertEqual(ws3.cell(r, 8).value, f"='1_Movimientos_Diarios'!I{src_row}")
                fill_rgb = str(ws3.cell(r, 8).fill.start_color.rgb or "")
                if tx.needs_review:
                    self.assertTrue(fill_rgb.endswith("FEF3C7"))
                self.assertEqual(ws3.cell(r, 9).value, f'=IF(H{r}="OTROS_EGRESOS",G{r},0)')

            self.assertAlmostEqual(total_exported, statement.totals.otros_egresos, places=2)
            total_row = 7 + len(otros_txs) + 1
            self.assertEqual(ws3.cell(total_row, 1).value, "TOTAL OTROS EGRESOS EXPORTADOS")
            self.assertEqual(ws3.cell(total_row, 7).value, f"=SUM(G8:G{total_row - 1})")
            self.assertEqual(ws3.cell(total_row, 8).value, f'=COUNTIF(H8:H{total_row - 1},"OTROS_EGRESOS")')
            self.assertEqual(ws3.cell(total_row, 9).value, f"=SUM(I8:I{total_row - 1})")

            # 4_Guia_Uso_Diario checks
            self.assertIn(statement.bank_name.upper(), str(ws4["A1"].value))
            self.assertIn(statement.sudeban_code, str(ws4["A1"].value))
            self.assertIn(statement.company_name, str(ws4["A2"].value))
            self.assertIn(statement.account_number, str(ws4["A2"].value))
            self.assertIn(statement.period_label, str(ws4["A2"].value))
            for step_num, row_num in enumerate(range(5, 13), start=1):
                self.assertEqual(ws4.cell(row_num, 1).value, step_num)
                self.assertTrue(str(ws4.cell(row_num, 2).value or "").strip())
                self.assertTrue(str(ws4.cell(row_num, 3).value or "").strip())
                self.assertTrue(str(ws4.cell(row_num, 4).value or "").strip())

            guia_text = " ".join(
                str(cell.value)
                for row in ws4.iter_rows(max_row=12, max_col=4)
                for cell in row
                if cell.value is not None
            )
            for sheet_ref in (
                "1_Movimientos_Diarios",
                "2_Conciliacion_Fiscal",
                "3_Otros_Egresos",
                "4_Guia_Uso_Diario",
            ):
                self.assertIn(sheet_ref, guia_text)

    def test_master_template_four_sheets_clean(self) -> None:
        from app.exporters.excel_exporter import DEFAULT_TEMPLATE_PATH

        self.assertTrue(DEFAULT_TEMPLATE_PATH.exists())
        wb = openpyxl.load_workbook(DEFAULT_TEMPLATE_PATH, data_only=False)
        self.assertEqual(
            wb.sheetnames,
            [
                "1_Movimientos_Diarios",
                "2_Conciliacion_Fiscal",
                "3_Otros_Egresos",
                "4_Guia_Uso_Diario",
            ],
        )
        self._assert_clean_workbook(wb, check_legacy=True)

        for prop_name in ("title", "subject", "description", "keywords", "creator", "lastModifiedBy"):
            prop_val = str(getattr(wb.properties, prop_name, "") or "").upper()
            self.assertNotIn("CYBER", prop_val, f"Found CYBER in wb.properties.{prop_name}")
            self.assertNotIn("CIBER", prop_val, f"Found CIBER in wb.properties.{prop_name}")

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        upper_val = cell.value.upper()
                        self.assertNotIn(
                            "CYBER",
                            upper_val,
                            f"Found CYBER in {sheet_name}!{cell.coordinate}: {cell.value!r}",
                        )
                        self.assertNotIn(
                            "CIBER",
                            upper_val,
                            f"Found CIBER in {sheet_name}!{cell.coordinate}: {cell.value!r}",
                        )

        ws1 = wb["1_Movimientos_Diarios"]
        ws2 = wb["2_Conciliacion_Fiscal"]
        ws3 = wb["3_Otros_Egresos"]
        ws4 = wb["4_Guia_Uso_Diario"]
        self.assertEqual(ws1["I7"].value, "[AUTO] Categoria Contable")
        self.assertEqual(ws2["E7"].value, "CREDITO / PAGO MOVIL Y TRANSF. BS.")
        self.assertIn("COMISION_PM_BDV", str(ws2["A43"].value))
        self.assertIn("COMISION_PM_BDV", str(ws2["E43"].value))
        self.assertIn("CONTROL MULTIBANCO (SUDEBAN)", str(ws3["A1"].value))
        self.assertEqual(ws3["C4"].value, 0)
        self.assertEqual(ws3["F5"].value, 0)
        self.assertEqual(ws3["G5"].value, "Control Conciliacion Fiscal (Fila 53 Bs.):")
        self.assertEqual(ws3["I5"].value, "='2_Conciliacion_Fiscal'!E53")
        self.assertEqual(ws3["H8"].value, "SIN_PENDIENTES")
        self.assertEqual(ws3["H9"].value, 0)

        self.assertEqual(
            ws4["A1"].value,
            "GUIA DE USO DIARIO Y CONCILIACION CONTABLE MULTIBANCO (SUDEBAN)",
        )
        for step_num, row_num in enumerate(range(5, 13), start=1):
            self.assertEqual(ws4.cell(row_num, 1).value, step_num)

    def test_legacy_template_migration_idempotent(self) -> None:
        from openpyxl.workbook.defined_name import DefinedName

        from app.exporters.excel_exporter import (
            SHEET_CONCILIACION,
            SHEET_MOVIMIENTOS,
            _migrate_template_workbook,
        )

        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "1_Movimientos_Diarios_BDV"
        ws1["I7"] = "[AUTO] Columna Cuadro Abuela"
        ws1.print_area = "$A$1:$I$657"

        ws2 = wb.create_sheet("2_Cuadro_Abuela_BDV")
        ws2["A6"] = "CONCILIACION DIARIA AUTOMATICA (VINCULADA A HOJA 1: 1_Movimientos_Diarios_BDV)"
        ws2["B8"] = (
            '=SUMIFS(\'1_Movimientos_Diarios_BDV\'!$F$8:$F$657,'
            '\'1_Movimientos_Diarios_BDV\'!$I$8:$I$657,"MTO_CTA")'
        )
        ws2["A43"] = "2. Comisiones Pago Movil Mismo Banco BDV [COMISION_PM_BDV]"
        ws2["E43"] = (
            '=SUMIFS(\'1_Movimientos_Diarios_BDV\'!$F$8:$F$657,'
            '\'1_Movimientos_Diarios_BDV\'!$I$8:$I$657,"COMISION_PM_BDV")'
        )
        ws2["F54"] = "Resumen del Cuadro Abuela"
        ws2.print_area = "$A$1:$I$54"

        wb.defined_names.add(
            DefinedName(
                name="LegacyMovRange",
                attr_text="'1_Movimientos_Diarios_BDV'!$A$1:$I$657",
            )
        )
        wb.defined_names.add(
            DefinedName(
                name="LegacyConcilRange",
                attr_text="'2_Cuadro_Abuela_BDV'!$A$1:$I$54",
            )
        )

        # First run migrates; second run must be strictly idempotent
        for _ in range(2):
            m_ws1, m_ws2 = _migrate_template_workbook(wb)
            self.assertEqual(m_ws1.title, SHEET_MOVIMIENTOS)
            self.assertEqual(m_ws2.title, SHEET_CONCILIACION)
            self.assertEqual(wb.sheetnames[:2], [SHEET_MOVIMIENTOS, SHEET_CONCILIACION])
            self.assertEqual(m_ws1["I7"].value, "[AUTO] Categoria Contable")
            self.assertEqual(
                m_ws2["A6"].value,
                "CONCILIACION DIARIA AUTOMATICA (VINCULADA A HOJA 1: 1_Movimientos_Diarios)",
            )
            self.assertEqual(
                m_ws2["B8"].value,
                '=SUMIFS(\'1_Movimientos_Diarios\'!$F$8:$F$657,'
                '\'1_Movimientos_Diarios\'!$I$8:$I$657,"MTO_CTA")',
            )
            self.assertIn("[COMISION_PM_BDV]", str(m_ws2["A43"].value))
            self.assertEqual(
                m_ws2["E43"].value,
                '=SUMIFS(\'1_Movimientos_Diarios\'!$F$8:$F$657,'
                '\'1_Movimientos_Diarios\'!$I$8:$I$657,"COMISION_PM_BDV")',
            )
            self.assertEqual(m_ws2["F54"].value, "Resumen del Cuadro de Conciliacion Fiscal")
            self.assertEqual(
                wb.defined_names["LegacyMovRange"].attr_text,
                "'1_Movimientos_Diarios'!$A$1:$I$657",
            )
            self.assertEqual(
                wb.defined_names["LegacyConcilRange"].attr_text,
                "'2_Conciliacion_Fiscal'!$A$1:$I$54",
            )
            self._assert_clean_workbook(wb, check_legacy=True)

    def test_bancamiga_corporate_commissions_and_principal_isolation(self) -> None:
        from app.parsers import classify_transaction

        corporate_nd_cases = [
            ("Comisión Crédito Inmediato", "COMISION_TRANSF"),
            ("Comisión Débito Inmediato", "COMISION_TRANSF"),
            ("ND Comisión Transferencia LBTR", "COMISION_TRANSF"),
            ("Comision Solicitud Transf. Otros Bancos", "COMISION_TRANSF"),
            ("Comisión Pago Móvil", "COMISION_PM_OTROS"),
            ("Comisión Punto de Venta", "COMISION_POS"),
            ("ND IGTF 2%", "IGTF_IMPUESTO"),
            ("Impuesto Grandes Transacciones Financieras", "IGTF_IMPUESTO"),
        ]
        for desc, expected_cat in corporate_nd_cases:
            self.assertEqual(
                classify_transaction(desc, "ND", "BANCAMIGA"),
                (expected_cat, False, None),
                f"Expected {expected_cat} for BANCAMIGA ND {desc!r}",
            )
            for other_bank in ("BDV", "BDT", "BANESCO", None):
                cat, rev, reason = classify_transaction(desc, "ND", other_bank)
                self.assertEqual(cat, "OTROS_EGRESOS", f"{desc!r} leaked to {cat} on {other_bank}")
                self.assertTrue(rev)
                self.assertTrue(reason)

        principal_outflows = (
            "ND Credito Inmediato",
            "ND Credito Inmediato Dist Cliente",
            "ND Debito Inmediato",
            "Transf. Internet Terceros",
            "ND Transf. Terc. Otros Bancos Pago Movil",
            "ND Transf. Terc. Mismo Banco P2C",
            "Salida de Fondos BCV",
            "Consumo Masterdebit Nacional - AUTOMERCADO",
            "Recarga Digitel",
        )
        for desc in principal_outflows:
            cat, rev, reason = classify_transaction(desc, "ND", "BANCAMIGA")
            self.assertEqual(cat, "OTROS_EGRESOS", f"Principal {desc!r} must stay OTROS_EGRESOS")
            self.assertTrue(rev)
            self.assertTrue(reason)

        corporate_nc_cases = [
            ("NC Transf. Distinto cliente Internet", "PAGO_MOVIL"),
            ("Entradas de Fondos BCV", "PAGO_MOVIL"),
            ("Entrada de Fondos BCV", "PAGO_MOVIL"),
        ]
        for desc, expected_cat in corporate_nc_cases:
            self.assertEqual(
                classify_transaction(desc, "NC", "BANCAMIGA"),
                (expected_cat, False, None),
                f"Expected {expected_cat} for BANCAMIGA NC {desc!r}",
            )
            for other_bank in ("BDV", "BDT", "BANESCO", None):
                cat, rev, reason = classify_transaction(desc, "NC", other_bank)
                self.assertEqual(cat, "OTROS_CREDITOS", f"{desc!r} leaked to {cat} on {other_bank}")
                self.assertTrue(rev)
                self.assertTrue(reason)

    def _assert_ooxml_cached_values(
        self,
        xlsx_bytes: bytes,
        statement: Any,
        *,
        end_row: int,
    ) -> None:
        import xml.etree.ElementTree as ET
        import zipfile

        NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        NS_REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

        with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            calc_pr = wb_root.find(f"{{{NS_MAIN}}}calcPr")
            self.assertIsNotNone(calc_pr, "Missing <calcPr> in xl/workbook.xml")
            self.assertEqual(calc_pr.get("calcMode"), "auto")
            self.assertEqual(calc_pr.get("fullCalcOnLoad"), "1")

            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_targets = {
                rel.get("Id"): rel.get("Target", "")
                for rel in rels_root.findall(f"{{{NS_PKG_REL}}}Relationship")
            }
            sheet_paths: dict[str, str] = {}
            for sheet_el in wb_root.findall(f".//{{{NS_MAIN}}}sheet"):
                rid = sheet_el.get(NS_REL_ATTR)
                target = rel_targets[rid].lstrip("/")
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                sheet_paths[sheet_el.get("name", "")] = target

            for sheet_name in (
                "1_Movimientos_Diarios",
                "2_Conciliacion_Fiscal",
                "3_Otros_Egresos",
            ):
                self.assertIn(sheet_name, sheet_paths)
                ws_root = ET.fromstring(zf.read(sheet_paths[sheet_name]))
                for cell_el in ws_root.findall(f".//{{{NS_MAIN}}}c"):
                    tags = [child.tag.split("}")[-1] for child in cell_el]
                    if "f" in tags:
                        self.assertIn("v", tags, f"Missing <v> for formula cell {sheet_name}!{cell_el.get('r')}")
                        self.assertLess(
                            tags.index("f"),
                            tags.index("v"),
                            f"<v> appears before <f> in {sheet_name}!{cell_el.get('r')}",
                        )
                    if cell_el.get("t") == "str":
                        self.assertIn("v", tags, f"Missing <v> on t='str' cell {sheet_name}!{cell_el.get('r')}")

        wb_formulas = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
        self._assert_clean_workbook(wb_formulas, check_legacy=True)
        self.assertTrue(str(wb_formulas["1_Movimientos_Diarios"]["E4"].value).startswith("="))
        self.assertTrue(str(wb_formulas["2_Conciliacion_Fiscal"]["C4"].value).startswith("="))
        self.assertTrue(str(wb_formulas["3_Otros_Egresos"]["I4"].value).startswith("="))

        wb_vals = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
        ws1 = wb_vals["1_Movimientos_Diarios"]
        ws2 = wb_vals["2_Conciliacion_Fiscal"]
        ws3 = wb_vals["3_Otros_Egresos"]

        self.assertAlmostEqual(float(ws1["E4"].value), statement.totals.total_debits, places=2)
        self.assertAlmostEqual(float(ws1["G4"].value), statement.totals.total_credits, places=2)
        self.assertEqual(ws1["I4"].value, len(statement.transactions))
        self.assertEqual(ws1["I8"].value, statement.transactions[0].category_code)
        if len(statement.transactions) < (end_row - 7):
            blank_row = 8 + len(statement.transactions)
            self.assertIn(ws1.cell(blank_row, 9).value, (None, ""))

        active_dates = sorted(
            {
                tx.tx_date.date() if isinstance(tx.tx_date, datetime.datetime) else tx.tx_date
                for tx in statement.transactions
            }
        )
        self.assertEqual(ws2["C4"].value, len(active_dates))
        for idx, d in enumerate(active_dates[:31]):
            cell_val = ws2.cell(8 + idx, 1).value
            self.assertIsInstance(cell_val, (datetime.date, datetime.datetime))
            parsed_date = cell_val.date() if isinstance(cell_val, datetime.datetime) else cell_val
            self.assertEqual(parsed_date, d)

        if len(active_dates) < 31:
            inactive_row = 8 + len(active_dates)
            self.assertIn(ws2.cell(inactive_row, 1).value, (None, ""))
            self.assertIn(ws2["A38"].value, (None, ""))

        for col_letter in ("B", "C", "D", "E", "F", "G", "H", "I"):
            self.assertIsInstance(ws2[f"{col_letter}39"].value, (int, float))

        self.assertAlmostEqual(float(ws2["E42"].value), statement.totals.comision_pm_otros, places=2)
        self.assertAlmostEqual(float(ws2["E43"].value), statement.totals.comision_pm_bdv, places=2)
        self.assertAlmostEqual(float(ws2["E44"].value), statement.totals.comision_transf, places=2)
        self.assertAlmostEqual(float(ws2["E45"].value), statement.totals.comision_pos, places=2)
        self.assertAlmostEqual(float(ws2["E46"].value), statement.totals.comision_otra, places=2)
        self.assertAlmostEqual(float(ws2["E47"].value), statement.totals.subtotal_comisiones_bancarias, places=2)
        self.assertAlmostEqual(float(ws2["E48"].value), statement.totals.mto_cta, places=2)
        self.assertAlmostEqual(float(ws2["E49"].value), statement.totals.igtf_impuesto, places=2)
        self.assertAlmostEqual(float(ws2["E50"].value), statement.totals.ret_islr, places=2)
        self.assertAlmostEqual(float(ws2["E51"].value), statement.totals.total_gastos_deducibles, places=2)
        self.assertAlmostEqual(float(ws2["E52"].value), statement.totals.total_cargos_bancarios_fiscales, places=2)
        self.assertAlmostEqual(float(ws2["E53"].value), statement.totals.otros_egresos, places=2)
        self.assertAlmostEqual(float(ws2["E54"].value), statement.totals.total_columna_h, places=2)

        otros_txs = [tx for tx in statement.transactions if tx.category_code == "OTROS_EGRESOS"]
        self.assertEqual(ws3["F4"].value, len(otros_txs))
        self.assertAlmostEqual(float(ws3["I4"].value), statement.totals.otros_egresos, places=2)
        self.assertEqual(ws3["F5"].value, 0)
        self.assertAlmostEqual(float(ws3["I5"].value), statement.totals.otros_egresos, places=2)
        total_row = (7 + len(otros_txs) + 1) if otros_txs else 9
        if otros_txs:
            first_otros = otros_txs[0]
            first_amt = float(abs(first_otros.debit) if first_otros.movement_type == "ND" else abs(first_otros.credit))
            self.assertEqual(ws3["H8"].value, "OTROS_EGRESOS")
            self.assertAlmostEqual(float(ws3["I8"].value), first_amt, places=2)
        self.assertAlmostEqual(float(ws3.cell(total_row, 7).value), statement.totals.otros_egresos, places=2)
        self.assertEqual(ws3.cell(total_row, 8).value, len(otros_txs))
        self.assertAlmostEqual(float(ws3.cell(total_row, 9).value), statement.totals.otros_egresos, places=2)

    def test_excel_cached_values_and_calc_mode_reconciliation(self) -> None:
        from app.exporters.excel_exporter import DEFAULT_TEMPLATE_PATH, export_statement_to_excel
        from app.parsers.base import compute_statement_totals
        from app.schemas.statement import NormalizedTransaction, ParsedStatement

        for pdf_path in (BDV_PDF, BDT_PDF, BANCAMIGA_PDF):
            statement = _parse_cached_sample(pdf_path)
            xlsx_bytes = export_statement_to_excel(statement)
            self._assert_ooxml_cached_values(xlsx_bytes, statement, end_row=657)

        txs = [
            NormalizedTransaction(
                row_index=i,
                excel_row=7 + i,
                tx_date=datetime.date(2026, 10, 1 + (i % 28)),
                reference=f"{i:013d}",
                description=f"PAGOMOVIL OTROS BANCOS {i}",
                movement_type="NC",
                debit=0.0,
                credit=10.0,
                category_code="PAGO_MOVIL",
                needs_review=False,
            )
            for i in range(1, 661)
        ]
        totals, alerts = compute_statement_totals(txs)
        extended_stmt = ParsedStatement(
            bank_code="BDV",
            bank_name="Banco de Venezuela",
            sudeban_code="0102",
            company_name="TEST EMPRESA C.A.",
            rif="J-123456789",
            account_number="0102****0001",
            period_label="01/10/2026 - 31/10/2026",
            transactions=txs,
            alerts=alerts,
            totals=totals,
        )
        extended_bytes = export_statement_to_excel(extended_stmt)
        self._assert_ooxml_cached_values(extended_bytes, extended_stmt, end_row=667)

        import xml.etree.ElementTree as ET
        import zipfile

        with zipfile.ZipFile(DEFAULT_TEMPLATE_PATH, "r") as zf:
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            calc_pr = wb_root.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}calcPr")
            self.assertIsNotNone(calc_pr)
            self.assertEqual(calc_pr.get("calcMode"), "auto")
            self.assertEqual(calc_pr.get("fullCalcOnLoad"), "1")
        tpl_vals = openpyxl.load_workbook(DEFAULT_TEMPLATE_PATH, data_only=True)
        self.assertEqual(tpl_vals["1_Movimientos_Diarios"]["I4"].value, 0)
        self.assertEqual(tpl_vals["2_Conciliacion_Fiscal"]["C4"].value, 0)
        self.assertEqual(tpl_vals["2_Conciliacion_Fiscal"]["E53"].value, 0)
        self.assertEqual(tpl_vals["3_Otros_Egresos"]["F4"].value, 0)


if __name__ == "__main__":
    unittest.main()
