from datetime import date, datetime
import re

from app.parsers.base import (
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
    r"^(\d{2}-\d{2}-\d{4})\s+(?:(?!NC\b|ND\b)(\S+)\s+)?(NC|ND)\s+(.+?)\s+([\d.,]+)\s+([\d.,]+)\s+(-?[\d.,]+)$"
)
_ACCOUNT_RE = re.compile(r"C[oó]digo\s+Cuenta\s*:\s*([0-9\*\-]+)", re.IGNORECASE)
_TOTAL_DEBITS_RE = re.compile(r"Total\s+D[eé]bitos\s*\((\d+)\)\s+(-?[\d.,]+)", re.IGNORECASE)
_TOTAL_CREDITS_RE = re.compile(r"Total\s+Cr[eé]ditos\s*\((\d+)\)\s+(-?[\d.,]+)", re.IGNORECASE)
_RIF_RE = re.compile(r"\b([JVGEC]-\d{7,9}-?\d?)\b", re.IGNORECASE)


class BDTParser(BaseBankParser):
    bank_code = "BDT"
    bank_name = "Banco Digital de los Trabajadores"
    sudeban_code = "0175"

    def parse(self, source: PdfSource) -> ParsedStatement:
        first_page_text = ""
        last_page_text = ""
        transactions: list[NormalizedTransaction] = []

        with open_pdf(source) as pdf:
            total_pages = len(pdf.pages)
            for page_idx, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                if page_idx == 0:
                    first_page_text = page_text
                if page_idx == total_pages - 1:
                    last_page_text = page_text

                for raw_line in page_text.splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    match = _TX_LINE_RE.match(line)
                    if not match:
                        continue

                    date_str, ref, mov_code, desc_raw, deb_str, cred_str, _ = match.groups()
                    tx_date: date = datetime.strptime(date_str, "%d-%m-%Y").date()
                    debit = abs(parse_venezuelan_amount(deb_str))
                    credit = abs(parse_venezuelan_amount(cred_str))

                    if debit > 0 and credit == 0:
                        movement_type = "ND"
                    elif credit > 0 and debit == 0:
                        movement_type = "NC"
                    else:
                        movement_type = mov_code

                    description = " ".join(desc_raw.split())
                    category_code, needs_review, review_reason = classify_transaction(
                        description, movement_type, self.bank_code
                    )

                    row_index = len(transactions) + 1
                    transactions.append(
                        NormalizedTransaction(
                            row_index=row_index,
                            excel_row=7 + row_index,
                            tx_date=tx_date,
                            reference=ref or "",
                            description=description,
                            movement_type=movement_type,
                            debit=round(debit, 2),
                            credit=round(credit, 2),
                            category_code=category_code,
                            needs_review=needs_review,
                            review_reason=review_reason,
                        )
                    )

        company_name = self._extract_company_name(first_page_text)
        rif_match = _RIF_RE.search(first_page_text)
        rif = rif_match.group(1).upper() if rif_match else ""

        acc_match = _ACCOUNT_RE.search(first_page_text)
        account_number = acc_match.group(1).strip() if acc_match else ""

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
            cleaned = re.sub(r"\s*Centro\s+de\s+Atenci[oó]n\s+BDT\s*$", "", line, flags=re.IGNORECASE).strip()
            if cleaned:
                return cleaned
        return ""
