"""End-to-end tests for multi-bank PDF parsing, Excel export, and API layer."""

from __future__ import annotations

import datetime
import io
import sys
import unittest
from collections import Counter
from pathlib import Path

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

if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))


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
        detected_bdv = detect_bank(BDV_PDF)
        detected_bdt = detect_bank(BDT_PDF)
        self.assertEqual(detected_bdv[0], "BDV")
        self.assertEqual(detected_bdt[0], "BDT")

    def test_bdv_real_pdf_extraction(self) -> None:
        from app.parsers import parse_statement_pdf

        statement = parse_statement_pdf(BDV_PDF)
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
        from app.parsers import classify_transaction, parse_statement_pdf

        statement = parse_statement_pdf(BDT_PDF)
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

    def test_excel_exporter_both_banks(self) -> None:
        from app.exporters.excel_exporter import export_statement_to_excel, save_statement_excel
        from app.parsers import parse_statement_pdf

        cases = [
            (
                BDV_PDF,
                SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BDV_OCT2026.xlsx",
            ),
            (
                BDT_PDF,
                SAMPLES_DIR / "ESTADO_DE_CUENTA_GENERADO_BDT_OCT2026.xlsx",
            ),
        ]

        for pdf_path, out_xlsx in cases:
            statement = parse_statement_pdf(pdf_path)
            xlsx_bytes = export_statement_to_excel(statement)
            self.assertGreater(len(xlsx_bytes), 10000)

            saved_path = save_statement_excel(statement, out_xlsx)
            self.assertTrue(saved_path.exists())

            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
            self.assertEqual(
                wb.sheetnames,
                ["1_Movimientos_Diarios_BDV", "2_Cuadro_Abuela_BDV", "3_Guia_Uso_Diario"],
            )

            ws1 = wb["1_Movimientos_Diarios_BDV"]
            ws2 = wb["2_Cuadro_Abuela_BDV"]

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
            self.assertEqual(ws1["I7"].value, "[AUTO] Columna Cuadro Abuela")

            self.assertEqual(ws2.max_column, 9)
            self.assertEqual(ws2["I7"].value, "MOVIMIENTO NETO DEL DIA BS.")
            self.assertIsNone(ws2["D4"].value)
            self.assertIn("$I$8:$I$657", str(ws2["B8"].value))
            self.assertIn("IGTF_IMPUESTO", str(ws2["A49"].value))
            self.assertIn("$I$8:$I$657", str(ws2["E49"].value))
            self.assertIn("OTROS_EGRESOS", str(ws2["A53"].value))
            self.assertIn("$I$8:$I$657", str(ws2["E53"].value))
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

            # Verify amber highlight on needs_review rows and no amber fill on reviewed=False rows
            review_checked = 0
            clean_checked = 0
            for tx in statement.transactions:
                row_num = 7 + tx.row_index
                fill_rgb = str(ws1.cell(row_num, 8).fill.start_color.rgb or "")
                if tx.needs_review:
                    self.assertTrue(fill_rgb.endswith("FEF3C7"), f"Row {row_num} expected FEF3C7, got {fill_rgb}")
                    review_checked += 1
                elif clean_checked < 5:
                    self.assertFalse(fill_rgb.endswith("FEF3C7"), f"Row {row_num} unexpectedly amber")
                    clean_checked += 1
            self.assertGreater(review_checked, 0)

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
        ws1 = wb["1_Movimientos_Diarios_BDV"]
        ws2 = wb["2_Cuadro_Abuela_BDV"]

        self.assertEqual(ws1.max_column, 9)
        self.assertEqual(ws2.max_column, 9)
        self.assertIn("667", str(ws1["E4"].value))
        self.assertIn("667", str(ws1["G4"].value))
        self.assertIn("667", str(ws1["I4"].value))
        self.assertIn("667", str(ws2["A8"].value))
        self.assertIn("$I$8:$I$667", str(ws2["E53"].value))
        self.assertEqual(ws1["A667"].value, 660)
        self.assertIsNone(ws1["H667"].value)
        self.assertEqual(ws1["I667"].value, '=IF(LEN(TRIM(H667))>0,TRIM(H667),"PAGO_MOVIL")')

    def test_router_and_app_import_safe(self) -> None:
        from app import main as app_main
        from app.routers import statements as statements_router

        self.assertTrue(hasattr(statements_router, "FASTAPI_AVAILABLE"))
        self.assertTrue(hasattr(app_main, "health_check"))
        health = app_main.health_check()
        self.assertEqual(health["status"], "ok")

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
            classify_transaction("CRÉDITO INMEDIATO 0134", "NC", "BANESCO"),
            ("PAGO_MOVIL", False, None),
        )
        self.assertEqual(
            classify_transaction("LIQUIDACIÓN POS 001", "NC", "BANESCO"),
            ("LIQ_POS", False, None),
        )
        self.assertEqual(
            classify_transaction("COMISIÓN PAGO MÓVIL BDV", "ND", "BDV"),
            ("COMISION_PM_BDV", False, None),
        )

    def test_classifier_bank_specific_dispatch_and_isolation(self) -> None:
        from app.parsers import BANK_RULES, UNIVERSAL_RULES, classify_transaction

        self.assertIn("BDV", BANK_RULES)
        self.assertIn("BDT", BANK_RULES)
        self.assertIn("NC", UNIVERSAL_RULES)
        self.assertIn("ND", UNIVERSAL_RULES)

        bdv_only_cases = [
            (
                "PAGO RECIBIDO OTROS BANCOS 0134",
                "NC",
                ("PAGO_MOVIL", False, None),
                "OTROS_CREDITOS",
                True,
            ),
            (
                "PAGOMOVILBDV 0105",
                "ND",
                ("COMISION_PM_OTROS", False, None),
                "OTROS_EGRESOS",
                True,
            ),
            (
                "COBRO COMISION PAG MOVIL BDV",
                "ND",
                ("COMISION_PM_BDV", False, None),
                "COMISION_OTRA",
                False,
            ),
            (
                "COM PAGO OTR BCOS 0134",
                "ND",
                ("COMISION_TRANSF", False, None),
                "COMISION_OTRA",
                False,
            ),
        ]
        for desc, mov_type, expected_bdv, expected_other_cat, expected_other_review in bdv_only_cases:
            for bdv_code in ("BDV", " bdv "):
                self.assertEqual(classify_transaction(desc, mov_type, bdv_code), expected_bdv)
            for other_bank in ("BDT", "BANESCO"):
                cat, needs_review, _ = classify_transaction(desc, mov_type, other_bank)
                self.assertEqual(cat, expected_other_cat)
                self.assertEqual(needs_review, expected_other_review)

        bdt_nc_cat, bdt_nc_rev, bdt_nc_reason = classify_transaction(
            "CR. INM. 0102 PAGO", "NC", "BDT"
        )
        self.assertEqual((bdt_nc_cat, bdt_nc_rev, bdt_nc_reason), ("PAGO_MOVIL", False, None))
        for other_bank in ("BDV", "BANESCO"):
            cat, needs_review, _ = classify_transaction("CR. INM. 0102 PAGO", "NC", other_bank)
            self.assertEqual(cat, "OTROS_CREDITOS")
            self.assertTrue(needs_review)

        self.assertEqual(
            classify_transaction("COM.VDG S7B", "ND", "BDT"),
            ("COMISION_PM_OTROS", False, None),
        )
        for other_bank in ("BDV", "BANESCO"):
            self.assertEqual(
                classify_transaction("COM.VDG S7B", "ND", other_bank),
                ("COMISION_OTRA", False, None),
            )

        self.assertEqual(
            classify_transaction("COM. CR. INM. 0102", "ND", "BDT"),
            ("COMISION_TRANSF", False, None),
        )
        for other_bank in ("BDV", "BANESCO"):
            self.assertEqual(
                classify_transaction("COM. CR. INM. 0102", "ND", other_bank),
                ("COMISION_OTRA", False, None),
            )

        self.assertEqual(
            classify_transaction("INTERESES LIQUIDACION", "NC", "BDT"),
            ("ABONO_INT", False, None),
        )

        # Unregistered bank falls back to UNIVERSAL_RULES
        for bank_code in ("BDV", "BDT", "BANESCO"):
            self.assertEqual(
                classify_transaction("PAGO/INT :260915-260930", "NC", bank_code),
                ("ABONO_INT", False, None),
            )
            self.assertEqual(
                classify_transaction("MANT AFIL CANAL VIRT SEP26", "ND", bank_code),
                ("MTO_CTA", False, None),
            )
        self.assertEqual(
            classify_transaction("ABONO INTERESES", "NC", "BANESCO"),
            ("ABONO_INT", False, None),
        )
        self.assertEqual(
            classify_transaction("MANTENIMIENTO DE CUENTA", "ND", "BANESCO"),
            ("MTO_CTA", False, None),
        )
        self.assertEqual(
            classify_transaction("IGTF LEY", "ND", "BANESCO"),
            ("IGTF_IMPUESTO", False, None),
        )
        unknown_cat, unknown_rev, _ = classify_transaction("CARGO DESCONOCIDO", "ND", "BANESCO")
        self.assertEqual(unknown_cat, "OTROS_EGRESOS")
        self.assertTrue(unknown_rev)

    def test_real_samples_exact_category_distribution_regression(self) -> None:
        from app.parsers import parse_statement_pdf

        bdv_statement = parse_statement_pdf(BDV_PDF)
        bdt_statement = parse_statement_pdf(BDT_PDF)

        bdv_counts = Counter(
            (tx.category_code, tx.needs_review) for tx in bdv_statement.transactions
        )
        bdt_counts = Counter(
            (tx.category_code, tx.needs_review) for tx in bdt_statement.transactions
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
                ("OTROS_EGRESOS", True): 19,
                ("COMISION_TRANSF", False): 20,
                ("IGTF_IMPUESTO", False): 7,
                ("OTROS_EGRESOS", False): 9,
            },
        )
        self.assertEqual(
            dict(bdt_counts),
            {
                ("LIQ_POS", False): 66,
                ("COMISION_POS", False): 66,
                ("PAGO_MOVIL", False): 8,
                ("OTROS_EGRESOS", True): 32,
                ("COMISION_PM_OTROS", False): 34,
                ("OTROS_EGRESOS", False): 3,
                ("COMISION_TRANSF", False): 15,
                ("MTO_CTA", False): 2,
                ("ABONO_INT", False): 2,
                ("RET_ISLR", False): 1,
                ("COMISION_OTRA", False): 1,
            },
        )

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


if __name__ == "__main__":
    unittest.main()
