import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.schemas.statement import CategoryCode

MovementType = Literal["ND", "NC"]


def _normalize_text(text: str) -> str:
    """Decompose accents, strip combining marks, uppercase, and collapse whitespace."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_upper = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).upper()
    return " ".join(ascii_upper.split())


normalize_description = _normalize_text


@dataclass(frozen=True)
class ClassificationRule:
    """Declarative rule matching normalized transaction descriptions."""

    category_code: CategoryCode
    any_tokens: tuple[str, ...] = ()
    all_tokens: tuple[str, ...] = ()
    predicate: Callable[[str], bool] | None = None
    needs_review: bool = False
    reason: str | None = None

    def matches(self, desc: str) -> bool:
        """Return True when all configured rule conditions hold against desc."""
        if not self.all_tokens and not self.any_tokens and self.predicate is None:
            return False
        if self.all_tokens and not all(token in desc for token in self.all_tokens):
            return False
        if self.any_tokens and not any(token in desc for token in self.any_tokens):
            return False
        if self.predicate is not None and not self.predicate(desc):
            return False
        return True


def _is_intereses_prefix(desc: str) -> bool:
    return desc == "INTERESES" or desc.startswith("INTERESES ")


BANK_RULES: dict[str, dict[MovementType, tuple[ClassificationRule, ...]]] = {
    "BDV": {
        "NC": (
            ClassificationRule(
                category_code="PAGO_MOVIL",
                any_tokens=("PAGO RECIBIDO OTROS BANCOS",),
            ),
        ),
        "ND": (
            ClassificationRule(category_code="COMISION_PM_OTROS", any_tokens=("PAGOMOVILBDV",)),
            ClassificationRule(
                category_code="COMISION_PM_BDV",
                any_tokens=(
                    "COBRO COMISION PAG MOVIL BDV",
                    "COMISION PAGO MOVIL BDV",
                    "COMISION PAG MOVIL",
                ),
            ),
            ClassificationRule(
                category_code="COMISION_TRANSF",
                any_tokens=("COM PAGO OTR BCOS", "COM PAGO OTRAS CTAS", "COM ERROR TRANS"),
            ),
        ),
    },
    "BDT": {
        "NC": (
            ClassificationRule(category_code="ABONO_INT", any_tokens=("INTERESES LIQUIDACION",)),
            ClassificationRule(
                category_code="LIQ_POS",
                any_tokens=("POS T/M", "POS T/E", "POS T/C"),
            ),
            ClassificationRule(category_code="PAGO_MOVIL", any_tokens=("CR. INM.", "CR.INM")),
        ),
        "ND": (
            ClassificationRule(
                category_code="COMISION_PM_OTROS",
                any_tokens=("COM.VDG", "COM.ADM VDG", "COM VDG"),
            ),
            ClassificationRule(
                category_code="COMISION_TRANSF",
                any_tokens=("COM. CR. INM.", "COM CR INM"),
            ),
        ),
    },
}

UNIVERSAL_RULES: dict[MovementType, tuple[ClassificationRule, ...]] = {
    "NC": (
        ClassificationRule(category_code="ABONO_INT", any_tokens=("ABONO INTERESES", "PAGO/INT")),
        ClassificationRule(category_code="ABONO_INT", predicate=_is_intereses_prefix),
        ClassificationRule(
            category_code="LIQ_POS",
            any_tokens=(
                "LIQUIDACION",
                "LOTE",
                "POS ",
                "PUNTO DE VENTA",
                "TDD",
                "TDC",
                "MAESTRO",
            ),
        ),
        ClassificationRule(
            category_code="PAGO_MOVIL",
            any_tokens=(
                "PAGOMOVIL",
                "PAGO MOVIL",
                "PAG MOVIL",
                "CREDITO INMEDIATO",
                "TRANSF",
            ),
        ),
    ),
    "ND": (
        ClassificationRule(
            category_code="MTO_CTA",
            any_tokens=(
                "MANTENIMIENTO",
                "MANT AFIL CANAL VIRT",
                "CARGO EMISION EDO DE CUENTA",
            ),
        ),
        ClassificationRule(
            category_code="RET_ISLR",
            any_tokens=("RETENCION IMPUESTO", "RETENCION DE INTERESES", "ISLR"),
        ),
        ClassificationRule(
            category_code="COMISION_TRANSF",
            all_tokens=("COM",),
            any_tokens=("TRANSF", "LBTR", "CAMARA", "ORDEN"),
        ),
        ClassificationRule(
            category_code="COMISION_POS",
            any_tokens=("COM POS", "COM. POS", "COMISION POS"),
        ),
        ClassificationRule(
            category_code="COMISION_POS",
            all_tokens=("COM",),
            any_tokens=("POS", "PUNTO", "TDD", "TDC", "MAESTRO", "TARJETA", "ELE", "AF"),
        ),
        ClassificationRule(
            category_code="COMISION_OTRA",
            any_tokens=(
                "INTERESES POR SOBREGIRO",
                "SOBREGIRO",
                "COMISION",
                "COM ",
                "COM.",
            ),
        ),
        ClassificationRule(
            category_code="IGTF_IMPUESTO",
            any_tokens=(
                "PAGO IMPUESTOS INTERNET",
                "IGTF",
                "GRANDES TRANSACCIONES",
                "IMPUESTO",
                "IMPTO",
                "SENIAT",
            ),
        ),
        ClassificationRule(
            category_code="OTROS_EGRESOS",
            any_tokens=("PAGO FOSPUCA", "N/D POS"),
            needs_review=False,
            reason=None,
        ),
    ),
}

_DEFAULT_CLASSIFICATION: dict[MovementType, tuple[CategoryCode, bool, str | None]] = {
    "NC": ("OTROS_CREDITOS", True, "Abono sin regla especifica - revisar en Columna H"),
    "ND": (
        "OTROS_EGRESOS",
        True,
        "Egreso o transferencia saliente - verificar categoria en Columna H",
    ),
}


def classify_transaction(
    description: str,
    movement_type: MovementType,
    bank_code: str | None = None,
) -> tuple[CategoryCode, bool, str | None]:
    """Deterministically classify a normalized transaction into one of the 13 universal codes."""
    if movement_type not in _DEFAULT_CLASSIFICATION:
        raise ValueError(f"Unsupported movement_type: {movement_type!r}")

    desc = _normalize_text(description)
    normalized_bank = bank_code.strip().upper() if bank_code else None

    if normalized_bank:
        for rule in BANK_RULES.get(normalized_bank, {}).get(movement_type, ()):
            if rule.matches(desc):
                return rule.category_code, rule.needs_review, rule.reason

    for rule in UNIVERSAL_RULES[movement_type]:
        if rule.matches(desc):
            return rule.category_code, rule.needs_review, rule.reason

    return _DEFAULT_CLASSIFICATION[movement_type]


__all__ = [
    "BANK_RULES",
    "ClassificationRule",
    "UNIVERSAL_RULES",
    "_normalize_text",
    "classify_transaction",
    "normalize_description",
]
