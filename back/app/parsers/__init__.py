from app.parsers.base import PdfSource, detect_bank_from_text, open_pdf
from app.parsers.bancamiga import BancamigaParser
from app.parsers.bdt import BDTParser
from app.parsers.bdv import BDVParser
from app.parsers.classifier import (
    BANK_RULES,
    UNIVERSAL_RULES,
    ClassificationRule,
    classify_transaction,
    normalize_description,
)
from app.schemas.statement import ParsedStatement


def detect_bank(source: PdfSource) -> tuple[str, str, str]:
    """Detect issuing Venezuelan bank from the first pages of a PDF statement."""
    chunks: list[str] = []
    with open_pdf(source) as pdf:
        for page in pdf.pages[:3]:
            text = page.extract_text() or ""
            if text:
                chunks.append(text)
    return detect_bank_from_text("\n".join(chunks))


def parse_statement_pdf(source: PdfSource, bank_code: str | None = None) -> ParsedStatement:
    """Detect bank (unless provided) and parse the PDF statement into a ParsedStatement."""
    if bank_code is None:
        detected_code, bank_name, _ = detect_bank(source)
    else:
        detected_code = bank_code.strip().upper()
        bank_name = detected_code

    parsers = {
        "BDV": BDVParser,
        "BDT": BDTParser,
        "BANCAMIGA": BancamigaParser,
    }
    parser_cls = parsers.get(detected_code)
    if parser_cls is None:
        raise ValueError(f"Banco '{detected_code}' ({bank_name}) aun no tiene parser soportado.")

    if bank_code is not None:
        try:
            actual_code, _, _ = detect_bank(source)
        except ValueError:
            actual_code = None
        if actual_code is not None and actual_code != detected_code:
            raise ValueError(
                f"El PDF corresponde a '{actual_code}', no se extrajeron movimientos validos para el banco '{detected_code}'."
            )

    statement = parser_cls().parse(source)
    if not statement.transactions:
        raise ValueError(
            f"No se extrajeron movimientos del estado de cuenta para el banco '{detected_code}'. "
            "Verifica que el banco seleccionado coincida con el PDF o que el archivo no sea un PDF escaneado."
        )
    return statement


__all__ = [
    "BANK_RULES",
    "BancamigaParser",
    "BDTParser",
    "BDVParser",
    "ClassificationRule",
    "UNIVERSAL_RULES",
    "classify_transaction",
    "detect_bank",
    "normalize_description",
    "parse_statement_pdf",
]
