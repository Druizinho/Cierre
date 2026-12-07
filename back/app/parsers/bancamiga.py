from datetime import date, datetime
import re

from app.parsers.base import (
    _FULL_ACCOUNT_RE,
    BaseBankParser,
    PdfSource,
    compute_statement_totals,
    infer_period_label,
    open_pdf,
    parse_venezuelan_amount,
)
from app.parsers.classifier import classify_transaction
from app.schemas.statement import NormalizedTransaction, ParsedStatement

_TX_LINE_RE = re.compile(
    r"^(\d{2}-\d{2}-\d{4})\s+(?:(\d+)\s+)?(.+?)\s+(-?[\d.,]+)\s+(-?[\d.,]+)\s+(-?[\d.,]+)$"
)
_IGNORE_LINE_RE = re.compile(
    r"^(?:Estado\s+de\s+cuenta\b|C[oó]digo\s+Cuenta\s*:|Centro\s+de\s+Atenci[oó]n\b|Direcci[oó]n\s*:|\(0500\)-TUBANCA\b|www\.bancamiga\.com\b|Detalle\s+de\s+Movimientos\b|Fecha\s+Referencia\b)",
    re.IGNORECASE,
)
_STOP_PAGE_RE = re.compile(
    r"^(?:Resumen\b|Total\s+D[eé]bitos\b|Total\s+Cr[eé]ditos\b|Saldo\s+Final\b|En\s+Bancamiga\s+Hacemos\s+Equipo|N[uú]mero\s+de\s+P[aá]ginas)",
    re.IGNORECASE,
)
_ACCOUNT_RE = re.compile(r"C[oó]digo\s+Cuenta:\s*([0-9\*\-]+)", re.IGNORECASE)
_TOTAL_DEBITS_RE = re.compile(r"Total\s+D[eé]bitos\s+\(?(\d+)\)?\s+(-?[\d.,]+)", re.IGNORECASE)
_TOTAL_CREDITS_RE = re.compile(r"Total\s+Cr[eé]ditos\s+\(?(\d+)\)?\s+(-?[\d.,]+)", re.IGNORECASE)
_RIF_RE = re.compile(r"\b([JVGEC]-\d{7,9}-?\d?)\b", re.IGNORECASE)


class BancamigaParser(BaseBankParser):
    bank_code = "BANCAMIGA"
    bank_name = "Bancamiga"
    sudeban_code = "0172"

    def parse(self, source: PdfSource) -> ParsedStatement:
        first_page_text = ""
        last_page_text = ""
        raw_rows: list[dict] = []

        with open_pdf(source) as pdf:
            total_pages = len(pdf.pages)
            for page_idx, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                if page_idx == 0:
                    first_page_text = page_text
                if page_idx == total_pages - 1:
                    last_page_text = page_text

                allow_continuation = False
                for raw_line in page_text.splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    if _STOP_PAGE_RE.match(line):
                        allow_continuation = False
                        break
                    if _IGNORE_LINE_RE.match(line):
                        continue

                    match = _TX_LINE_RE.match(line)
                    if match:
                        date_str, ref, desc_raw, deb_str, cred_str, _ = match.groups()
                        tx_date: date = datetime.strptime(date_str, "%d-%m-%Y").date()
                        debit = abs(parse_venezuelan_amount(deb_str))
                        credit = abs(parse_venezuelan_amount(cred_str))
                        desc_clean = " ".join(desc_raw.split())

                        if debit > 0 and credit == 0:
                            movement_type = "ND"
                        elif credit > 0 and debit == 0:
                            movement_type = "NC"
                        else:
                            movement_type = "NC" if desc_clean.upper().startswith("NC ") else "ND"

                        raw_rows.append(
                            {
                                "tx_date": tx_date,
                                "reference": ref or "",
                                "desc_parts": [desc_clean],
                                "movement_type": movement_type,
                                "debit": round(debit, 2),
                                "credit": round(credit, 2),
                            }
                        )
                        allow_continuation = True
                    elif allow_continuation and raw_rows:
                        raw_rows[-1]["desc_parts"].append(line)

        if not raw_rows:
            raise ValueError("No se extrajeron movimientos validos para Bancamiga (0172).")

        transactions: list[NormalizedTransaction] = []
        for idx, item in enumerate(raw_rows, start=1):
            description = " ".join(" ".join(item["desc_parts"]).split())
            mov_type = item["movement_type"]
            category_code, needs_review, review_reason = classify_transaction(
                description, mov_type, self.bank_code
            )
            transactions.append(
                NormalizedTransaction(
                    row_index=idx,
                    excel_row=7 + idx,
                    tx_date=item["tx_date"],
                    reference=item["reference"],
                    description=description,
                    movement_type=mov_type,
                    debit=item["debit"],
                    credit=item["credit"],
                    category_code=category_code,
                    needs_review=needs_review,
                    review_reason=review_reason,
                )
            )

        company_name = self._extract_company_name(first_page_text)
        rif = ""
        for m in _RIF_RE.finditer(first_page_text):
            candidate = m.group(1).upper()
            if candidate.replace("-", "") != "J316287599":
                rif = candidate
                break

        acc_match = _ACCOUNT_RE.search(first_page_text)
        if acc_match:
            account_number = acc_match.group(1).strip()
        else:
            full_acc_match = _FULL_ACCOUNT_RE.search(first_page_text)
            account_number = full_acc_match.group(0).strip() if full_acc_match else ""

        summary_text = f"{last_page_text}\n{first_page_text}"
        rep_debits: float | None = None
        rep_debits_count: int | None = None
        deb_match = _TOTAL_DEBITS_RE.search(summary_text)
        if deb_match:
            rep_debits_count = int(deb_match.group(1))
            rep_debits = abs(parse_venezuelan_amount(deb_match.group(2)))

        rep_credits: float | None = None
        rep_credits_count: int | None = None
        cred_match = _TOTAL_CREDITS_RE.search(summary_text)
        if cred_match:
            rep_credits_count = int(cred_match.group(1))
            rep_credits = abs(parse_venezuelan_amount(cred_match.group(2)))

        rep_count: int | None = None
        if rep_debits_count is not None and rep_credits_count is not None:
            rep_count = rep_debits_count + rep_credits_count

        totals, alerts = compute_statement_totals(transactions)
        period_label = infer_period_label(transactions)

        return ParsedStatement(
            bank_code=self.bank_code,
            bank_name=self.bank_name,
            sudeban_code=self.sudeban_code,
            company_name=company_name,
            rif=rif,
            account_number=account_number,
            period_label=period_label,
            reported_total_debits=rep_debits,
            reported_total_credits=rep_credits,
            reported_transactions_count=rep_count,
            transactions=transactions,
            alerts=alerts,
            totals=totals,
        )

    def _extract_company_name(self, first_page_text: str) -> str:
        for raw_line in first_page_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if re.match(r"^C[oó]digo\s+Cuenta\s*:", line, re.IGNORECASE):
                break
            if re.match(
                r"^(?:Estado\s+de\s+cuenta\b|Centro\s+de\s+Atenci[oó]n\b)",
                line,
                re.IGNORECASE,
            ):
                continue
            cleaned = re.sub(
                r"\s*Centro\s+de\s+Atenci[oó]n\s+Bancamiga\s*$",
                "",
                line,
                flags=re.IGNORECASE,
            ).strip()
            if cleaned:
                return cleaned
        return ""
