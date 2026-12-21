"""Conciliação física offline de movimentos ERP previamente normalizados."""
import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import StringIO

ZERO = Decimal(0)
KINDS = {"entrada": 1, "saida": -1, "transferencia_entrada": 1, "transferencia_saida": -1}
TRANSFER = {"transferencia_entrada", "transferencia_saida"}


def _quantity(value):
    if isinstance(value, (float, bool)):
        raise ValueError("Use quantidades decimais exatas.")
    number = Decimal(value)
    if not number.is_finite() or number < 0:
        raise ValueError("Quantidade inválida.")
    return number


@dataclass(frozen=True, order=True)
class StockKey:
    establishment: str
    product: str
    variant: str
    unit: str

    def __post_init__(self):
        if any(not isinstance(x, str) or x != x.strip() for x in
               (self.establishment, self.product, self.variant, self.unit)):
            raise ValueError("Identificadores devem ser textos sem espaços externos.")
        if not self.establishment or not self.product or not self.unit:
            raise ValueError("Estabelecimento, produto e unidade são obrigatórios.")


@dataclass(frozen=True)
class Snapshot:
    date: date
    quantities: dict[StockKey, Decimal]


@dataclass(frozen=True)
class Movement:
    date: date
    id: str
    kind: str
    key: StockKey
    quantity: Decimal
    transfer_id: str = ""


def import_movements_csv(content: str, *, delimiter=",") -> tuple[Movement, ...]:
    """Contrato ISO: date,id,kind,establishment,product,variant,unit,quantity,transfer_id."""
    reader = csv.DictReader(StringIO(content.lstrip("\ufeff")), delimiter=delimiter)
    columns = {"date", "id", "kind", "establishment", "product", "variant", "unit", "quantity", "transfer_id"}
    if not reader.fieldnames or set(reader.fieldnames) != columns or len(reader.fieldnames) != len(columns):
        raise ValueError("Cabeçalho CSV incompatível com o contrato normalizado.")
    rows = []
    for line, raw in enumerate(reader, 2):
        if None in raw or any(v is None for v in raw.values()):
            raise ValueError(f"Colunas inválidas na linha {line}.")
        v = {k: val.strip() for k, val in raw.items()}
        try:
            # O contrato usa ponto decimal e data ISO.
            if not v["quantity"] or any(c not in "0123456789." for c in v["quantity"]):
                raise ValueError("Quantidade deve usar ponto decimal.")
            movement = Movement(date.fromisoformat(v["date"]), v["id"], v["kind"],
                StockKey(v["establishment"], v["product"], v["variant"], v["unit"]),
                _quantity(v["quantity"]), v["transfer_id"])
            _validate(movement)
            rows.append(movement)
        except (ValueError, ArithmeticError) as error:
            raise ValueError(f"Movimento inválido na linha {line}.") from error
    return tuple(rows)


def _validate(movement):
    if not isinstance(movement.date, date) or not movement.id or movement.id != movement.id.strip():
        raise ValueError("Data ou identificador de movimento inválido.")
    if movement.kind not in KINDS or _quantity(movement.quantity) <= 0:
        raise ValueError("Tipo ou quantidade de movimento inválido.")
    if (movement.kind in TRANSFER) != bool(movement.transfer_id):
        raise ValueError("Informe identificador de transferência somente nas transferências.")


@dataclass(frozen=True)
class Contribution:
    id: str
    date: date
    kind: str
    change: Decimal
    transfer_id: str


@dataclass(frozen=True)
class Difference:
    key: StockKey
    opening: Decimal
    changes: tuple[Contribution, ...]
    expected: Decimal
    counted: Decimal | None
    difference: Decimal | None
    status: str


def reconcile_movements(prior: Snapshot, movements, final: Snapshot) -> tuple[Difference, ...]:
    """Diferença = contagem física menos saldo esperado. Ausência na contagem fica pendente."""
    if final.date < prior.date:
        raise ValueError("A data final deve ser igual ou posterior à posição anterior.")
    opening = {key: _quantity(qty) for key, qty in prior.quantities.items()}
    counted = {key: _quantity(qty) for key, qty in final.quantities.items()}
    unique = {}
    for movement in movements:
        _validate(movement)
        if movement.id in unique and unique[movement.id] != movement:
            raise ValueError("Identificador de movimento repetido com dados divergentes.")
        unique[movement.id] = movement
    selected = sorted((m for m in unique.values() if prior.date < m.date <= final.date),
                      key=lambda m: (m.date, m.id))
    transfers = {}
    for m in selected:
        if m.kind in TRANSFER:
            transfers.setdefault(m.transfer_id, []).append(m)
    for pair in transfers.values():
        if len(pair) != 2:
            raise ValueError("Transferência sem par único no período.")
        a, b = pair
        if ({a.kind, b.kind} != TRANSFER or a.quantity != b.quantity or a.date != b.date
                or a.key.establishment == b.key.establishment
                or (a.key.product, a.key.variant, a.key.unit) != (b.key.product, b.key.variant, b.key.unit)):
            raise ValueError("Transferência sem correspondência de produto, unidade, data ou quantidade.")
    changes = {}
    for m in selected:
        changes.setdefault(m.key, []).append(Contribution(m.id, m.date, m.kind,
            _quantity(m.quantity) * KINDS[m.kind], m.transfer_id))
    results = []
    for key in sorted(opening.keys() | counted.keys() | changes.keys()):
        start = opening.get(key, ZERO)
        entries = tuple(changes.get(key, ()))
        expected = start + sum((entry.change for entry in entries), ZERO)
        actual = counted.get(key)
        diff = actual - expected if actual is not None else None
        status = ("sem_contagem" if actual is None else "saldo_negativo" if expected < 0
                  else "conciliado" if diff == 0 else "divergente")
        results.append(Difference(key, start, entries, expected, actual, diff, status))
    return tuple(results)
