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
    r"^(?:(\d{8,16})\s+)?(.+?)\s+(\d{2}/\d{2}/\d{4})\s+(SI|ND|NC)\s+(-?[\d.,]+)\s+(-?[\d.,]+)\s+(-?[\d.,]+)$"
)
_IGNORE_LINE_RE = re.compile(
    r"^(?:Referencia\s+Descripci[oó]n\s+Fecha|Banco\s+de\s+Venezuela|P[aá]gina:\s*\d+/\d+|Pagina:\s*\d+/\d+)",
    re.IGNORECASE,
)
_RIF_RE = re.compile(r"\b([JVGEC]-\d{7,9}-?\d?)\b", re.IGNORECASE)
_ACCOUNT_RE = re.compile(r"\b(0102[\d\-\*]{6,20})\b")
_DEBITS_REPORTED_RE = re.compile(r"Total\s+D[eé]bitos\s*(?:\((\d+)\))?\s*:?\s*(-?[\d.,]+)", re.IGNORECASE)
_CREDITS_REPORTED_RE = re.compile(r"Total\s+Cr[eé]ditos\s*(?:\((\d+)\))?\s*:?\s*(-?[\d.,]+)", re.IGNORECASE)
_COUNT_REPORTED_RE = re.compile(r"(?:Cantidad|Total)\s+de\s+Movimientos\s*:?\s*(\d+)", re.IGNORECASE)
_PERIOD_RE = re.compile(r"Desde\s+(\d{2}/\d{2}/\d{4})\s+Hasta\s+(\d{2}/\d{2}/\d{4})", re.IGNORECASE)


class BDVParser(BaseBankParser):
    bank_code = "BDV"
    bank_name = "Banco de Venezuela"
    sudeban_code = "0102"

    def parse(self, source: PdfSource) -> ParsedStatement:
        raw_rows: list[dict] = []
        first_page_text = ""

        with open_pdf(source) as pdf:
            for page_idx, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                if page_idx == 0:
                    first_page_text = page_text

                for raw_line in page_text.splitlines():
                    line = raw_line.strip()
                    if not line or _IGNORE_LINE_RE.match(line):
                        continue

                    match = _TX_LINE_RE.match(line)
                    if match:
                        ref, desc, date_str, mov_type, deb_str, cred_str, _ = match.groups()
                        if mov_type == "SI":
                            continue

                        tx_date: date = datetime.strptime(date_str, "%d/%m/%Y").date()
                        debit = abs(parse_venezuelan_amount(deb_str))
                        credit = abs(parse_venezuelan_amount(cred_str))

                        raw_rows.append(
                            {
                                "reference": ref or "",
                                "desc_parts": [desc.strip()],
                                "tx_date": tx_date,
                                "movement_type": mov_type,
                                "debit": debit if mov_type == "ND" else 0.0,
                                "credit": credit if mov_type == "NC" else 0.0,
                            }
                        )
                    elif raw_rows:
                        raw_rows[-1]["desc_parts"].append(line)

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
                    debit=round(item["debit"], 2),
                    credit=round(item["credit"], 2),
                    category_code=category_code,
                    needs_review=needs_review,
                    review_reason=review_reason,
                )
            )

        totals, alerts = compute_statement_totals(transactions)

        company_name, rif, account_number, period_label, rep_debits, rep_credits, rep_count = (
            self._extract_optional_header(first_page_text, transactions)
        )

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

    def _extract_optional_header(
        self, first_page_text: str, transactions: list[NormalizedTransaction]
    ) -> tuple[str, str, str, str, float | None, float | None, int | None]:
        rif = ""
        for m in _RIF_RE.finditer(first_page_text):
            candidate = m.group(1).upper()
            if candidate != "G-20009997-6":
                rif = candidate
                break

        acc_match = _ACCOUNT_RE.search(first_page_text)
        account_number = acc_match.group(1) if acc_match else ""

        period_match = _PERIOD_RE.search(first_page_text)
        if period_match:
            period_label = f"{period_match.group(1)} - {period_match.group(2)}"
        else:
            period_label = infer_period_label(transactions)

        rep_debits: float | None = None
        deb_match = _DEBITS_REPORTED_RE.search(first_page_text)
        if deb_match:
            rep_debits = abs(parse_venezuelan_amount(deb_match.group(2)))

        rep_credits: float | None = None
        cred_match = _CREDITS_REPORTED_RE.search(first_page_text)
        if cred_match:
            rep_credits = abs(parse_venezuelan_amount(cred_match.group(2)))

        rep_count: int | None = None
        cnt_match = _COUNT_REPORTED_RE.search(first_page_text)
        if cnt_match:
            rep_count = int(cnt_match.group(1))

        company_name = ""
        for line in first_page_text.splitlines():
            clean = line.strip()
            if clean.upper().startswith(("EMPRESA:", "TITULAR:", "CLIENTE:", "RAZON SOCIAL:")):
                company_name = clean.split(":", 1)[1].strip()
                break

        return company_name, rif, account_number, period_label, rep_debits, rep_credits, rep_count
