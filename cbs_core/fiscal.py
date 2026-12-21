"""Modelo de simulação CBS. Premissas e evidências devem ser validadas pelo responsável fiscal."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

ZERO = Decimal("0")
CENT = Decimal("0.01")
RATE = Decimal("0.0925")


def decimal(value):
    if isinstance(value, (float, bool)):
        raise ValueError("Use Decimal, texto decimal ou inteiro")
    result = Decimal(value)
    if not result.is_finite() or result < 0:
        raise ValueError("Valor deve ser finito e não negativo")
    return result


def money(value):
    return decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ImportComponents:
    pis_importacao: Decimal
    cofins_importacao: Decimal
    adicionais_vedados: Decimal = ZERO

    def credit(self):
        # Componentes são valores de crédito já apurados e comprovados.
        total = decimal(self.pis_importacao) + decimal(self.cofins_importacao) - decimal(self.adicionais_vedados)
        if total < 0:
            raise ValueError("Reduções excedem os componentes")
        return money(total)


@dataclass(frozen=True)
class FiscalRow:
    id: str
    amount: Decimal
    origin: str = "desconhecida"
    regime: str = "desconhecido"
    eligible_fraction: Decimal | None = None
    previously_credited: bool | None = None
    forbidden: bool | None = None
    direct_import_proof: bool = False
    import_components: ImportComponents | None = None
    evidence: str = ""
    review_required: bool = False


@dataclass(frozen=True)
class Result:
    id: str
    status: str
    eligible_base: Decimal
    excluded_base: Decimal
    pending_base: Decimal
    credit: Decimal
    reason: str


def evaluate_row(row: FiscalRow, rate=RATE) -> Result:
    amount = decimal(row.amount)
    if amount != money(amount):
        raise ValueError("Base monetária deve ter precisão de centavos")
    rate = decimal(rate)
    if rate > 1:
        raise ValueError("Alíquota deve ser uma fração entre zero e um")

    def result(status, eligible=ZERO, excluded=ZERO, pending=ZERO, credit=ZERO, reason=""):
        return Result(row.id, status, eligible, excluded, pending, credit, reason)

    if row.review_required or not row.evidence.strip():
        return result("pendente", pending=amount, reason="Revisão ou evidência necessária")
    if row.previously_credited is True or row.forbidden is True:
        return result("excluido", excluded=amount, reason="Crédito anterior ou vedação comprovada")
    if row.previously_credited is not False or row.forbidden is not False:
        return result("pendente", pending=amount, reason="Histórico de crédito e vedações requerem confirmação")
    if row.origin == "importacao_direta":
        if row.regime != "art_381_confirmado":
            return result("pendente", pending=amount, reason="Hipótese fiscal da importação requer confirmação")
        if not row.direct_import_proof or row.import_components is None:
            return result("pendente", pending=amount, reason="Comprovação da importação e componentes necessária")
        return result("elegivel", eligible=amount, credit=row.import_components.credit(), reason="Componentes comprovados")
    if row.origin != "nacional":
        return result("pendente", pending=amount, reason="Origem requer análise")
    if row.regime not in ("cumulativo", "misto"):
        return result("pendente", pending=amount, reason="Regime requer análise fiscal")
    if row.regime == "misto" and row.eligible_fraction is None:
        return result("pendente", pending=amount, reason="Fração elegível necessária")
    fraction = decimal(row.eligible_fraction) if row.eligible_fraction is not None else Decimal("1")
    if fraction > 1:
        raise ValueError("Fração elegível deve estar entre zero e um")
    eligible = money(amount * fraction)
    excluded = amount - eligible
    status = "elegivel" if not excluded else ("excluido" if not eligible else "parcial")
    return result(status, eligible, excluded, credit=money(eligible * rate), reason="Fração elegível documentada")


@dataclass(frozen=True)
class Summary:
    eligible_base: Decimal
    excluded_base: Decimal
    pending_base: Decimal
    credit: Decimal
    f150_allowed: bool
    theoretical_credit: Decimal
    difference: Decimal


def summarize(rows: Iterable[FiscalRow], rate=RATE) -> Summary:
    rows = list(rows)
    if len({r.id for r in rows}) != len(rows):
        raise ValueError("Identificadores fiscais duplicados")
    results = [evaluate_row(row, rate) for row in rows]
    eligible = sum((r.eligible_base for r in results), ZERO)
    excluded = sum((r.excluded_base for r in results), ZERO)
    pending = sum((r.pending_base for r in results), ZERO)
    credit = sum((r.credit for r in results), ZERO)
    theoretical = money(sum((decimal(r.amount) for r in rows), ZERO) * decimal(rate))
    return Summary(eligible, excluded, pending, credit, not any(r.status == "pendente" for r in results),
                   theoretical, credit - theoretical)


def installment_schedule(credit, periods=12):
    """Prévia de parcelas iguais arredondadas. A diferença exige revisão."""
    credit = money(credit)
    if not isinstance(periods, int) or isinstance(periods, bool) or periods < 1:
        raise ValueError("Quantidade de períodos inválida")
    return (money(credit / periods),) * periods


def installment_difference(credit, periods=12):
    """Diferença da soma das parcelas simuladas em relação ao crédito."""
    return sum(installment_schedule(credit, periods), ZERO) - money(credit)


def reversal_amount(returned_base, original_base, original_credit, already_reversed=ZERO):
    """Estorno proporcional limitado ao crédito original ainda disponível."""
    returned_base, original_base = decimal(returned_base), decimal(original_base)
    original_credit, already_reversed = money(original_credit), money(already_reversed)
    if original_base == 0 or returned_base > original_base or already_reversed > original_credit:
        raise ValueError("Base ou estorno inválido")
    return min(money(returned_base / original_base * original_credit), original_credit - already_reversed)


@dataclass(frozen=True)
class F150Projection:
    group_id: str
    allowed: bool
    reason: str
    eligible_base: Decimal | None = None
    monthly_base: Decimal | None = None
    monthly_pis: Decimal | None = None
    monthly_cofins: Decimal | None = None
    projected_1980: Decimal | None = None
    ungrouped_theoretical: Decimal | None = None
    difference: Decimal | None = None


def project_domestic_f150(rows: Iterable[FiscalRow], group_id: str) -> F150Projection:
    """Simula um grupo doméstico homogêneo previamente identificado pelo responsável."""
    rows = list(rows)
    if not group_id.strip() or not rows:
        return F150Projection(group_id, False, "Grupo identificado e itens necessários")
    summary = summarize(rows)
    if not summary.f150_allowed:
        return F150Projection(group_id, False, "Há itens pendentes")
    if any(row.origin != "nacional" for row in rows):
        return F150Projection(group_id, False, "O grupo deve conter somente origem nacional")
    regimes = {row.regime for row in rows}
    if len(regimes) != 1 or not regimes.issubset({"cumulativo", "misto"}):
        return F150Projection(group_id, False, "O grupo deve ter regime homogêneo")
    fractions = {decimal(row.eligible_fraction) if row.eligible_fraction is not None else Decimal(1)
                 for row in rows}
    if len(fractions) != 1:
        return F150Projection(group_id, False, "O grupo deve ter fração elegível homogênea")
    monthly_base = money(summary.eligible_base / 12)
    monthly_pis = money(monthly_base * Decimal("0.0165"))
    monthly_cofins = money(monthly_base * Decimal("0.076"))
    projected = (monthly_pis + monthly_cofins) * 12
    theoretical = money(summary.eligible_base * RATE)
    return F150Projection(group_id, True, "Projeção preliminar sujeita à validação fiscal",
                         summary.eligible_base, monthly_base, monthly_pis, monthly_cofins,
                         projected, theoretical, projected - theoretical)
