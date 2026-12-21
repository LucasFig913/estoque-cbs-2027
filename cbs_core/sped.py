"""Leitura de apoio do Bloco H da EFD ICMS/IPI, sem validação ou transmissão fiscal.

Campos conforme Guia Prático EFD-ICMS/IPI, versão 3.1.8, registros
0000, 0150, 0190, 0200, 0220, H005 e H010. A versão do arquivo
é preservada para análise do responsável.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
import re

MAX_BYTES = 50 * 1024 * 1024
MAX_LINES = 500_000
ZERO = Decimal(0)


@dataclass(frozen=True)
class Product:
    code: str
    description: str
    unit: str
    item_type: str
    ncm: str


@dataclass(frozen=True)
class Participant:
    code: str
    name: str


@dataclass(frozen=True)
class Conversion:
    code: str
    unit: str
    factor: Decimal


@dataclass(frozen=True)
class InventoryLine:
    source_line: int
    code: str
    unit: str
    quantity: Decimal
    unit_cost: Decimal
    total: Decimal
    ownership: str
    participant: str
    income_tax_total: Decimal | None = None


@dataclass
class InventorySection:
    date: date
    reason: str
    declared_total: Decimal
    items: list[InventoryLine] = field(default_factory=list)

    @property
    def item_total(self):
        return sum((item.total for item in self.items), ZERO)

    @property
    def difference(self):
        return self.item_total - self.declared_total


@dataclass
class SpedInventory:
    version: str
    start: date
    end: date
    cnpj: str | None
    units: dict[str, str]
    products: dict[str, Product]
    participants: dict[str, Participant]
    conversions: dict[tuple[str, str], Conversion]
    sections: list[InventorySection]
    warnings: list[str]


def _date(value):
    if not re.fullmatch(r"\d{8}", value):
        raise ValueError("Data EFD inválida.")
    try:
        return datetime.strptime(value, "%d%m%Y").date()
    except ValueError as error:
        raise ValueError("Data EFD inválida.") from error


def _number(value):
    if not re.fullmatch(r"\d+(?:,\d+)?", value) or len(value) > 32:
        raise ValueError("Número EFD inválido.")
    return Decimal(value.replace(",", "."))


def _get(fields, index):
    return fields[index] if index < len(fields) else ""


def parse_sped(data: bytes) -> SpedInventory:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Arquivo EFD vazio ou acima do limite de 50 MB.")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            content = data.decode("cp1252")
        except UnicodeDecodeError as error:
            raise ValueError("Codificação EFD não reconhecida.") from error
    units, products, participants, conversions = {}, {}, {}, {}
    sections, warnings = [], []
    header = None
    product = section = None
    for line_number, line in enumerate(content.splitlines(), 1):
        if line_number > MAX_LINES:
            raise ValueError("Arquivo EFD excede o limite de linhas.")
        if not line:
            continue
        if not line.startswith("|") or not line.endswith("|"):
            raise ValueError(f"Estrutura inválida na linha {line_number}.")
        f = line[1:-1].split("|")
        reg = f[0]
        g = lambda i: _get(f, i)
        try:
            if reg == "0000":
                if header is not None:
                    raise ValueError("Mais de um registro 0000.")
                cnpj = g(6) or None
                if cnpj is not None and not re.fullmatch(r"\d{14}", cnpj):
                    raise ValueError("CNPJ do registro 0000 inválido.")
                header = (g(1), _date(g(3)), _date(g(4)), cnpj)
            if reg == "0190":
                if not g(1) or g(1) in units:
                    raise ValueError("Unidade ausente ou duplicada.")
                units[g(1)] = g(2)
            if reg == "0150":
                if not g(1) or g(1) in participants:
                    raise ValueError("Participante ausente ou duplicado.")
                participants[g(1)] = Participant(g(1), g(2))
            if reg == "0200":
                if not g(1) or g(1) in products:
                    raise ValueError("Produto ausente ou duplicado.")
                product = Product(g(1), g(2), g(5), g(6), g(7))
                products[g(1)] = product
            elif reg == "0220":
                if product is None:
                    raise ValueError("0220 sem produto 0200.")
                key = (product.code, g(1))
                factor = _number(g(2))
                if not g(1) or factor <= 0 or key in conversions:
                    raise ValueError("Conversão inválida ou duplicada.")
                conversions[key] = Conversion(product.code, g(1), factor)
            elif reg not in {"0205", "0206", "0210", "0221"}:
                product = None
            if reg == "H005":
                reason = g(3)
                if reason not in {"01", "02", "03", "04", "05", "06"}:
                    raise ValueError("Motivo H005 inválido.")
                section = InventorySection(_date(g(1)), reason, _number(g(2)))
                sections.append(section)
            elif reg == "H010":
                if section is None:
                    raise ValueError("H010 sem H005.")
                if not g(1) or not g(2) or g(6) not in {"0", "1", "2"}:
                    raise ValueError("Item H010 inválido.")
                section.items.append(InventoryLine(line_number, g(1), g(2), _number(g(3)),
                                                   _number(g(4)), _number(g(5)), g(6), g(7),
                                                   _number(g(10)) if g(10) else None))
            elif reg not in {"H020", "H030"}:
                section = None
        except ValueError as error:
            raise ValueError(f"Linha {line_number}. {error}") from error
    if header is None:
        raise ValueError("Registro 0000 ausente.")
    if header[1] > header[2]:
        raise ValueError("Período EFD inválido.")
    for s in sections:
        if s.difference:
            warnings.append(f"H005 {s.date.isoformat()} motivo {s.reason} diverge da soma H010.")
        if s.date > header[2]:
            warnings.append("Data H005 posterior ao fim do período EFD.")
        for item in s.items:
            prod = products.get(item.code)
            if not prod or prod.unit != item.unit or item.unit not in units:
                warnings.append(f"H010 linha {item.source_line} exige revisão de produto ou unidade.")
            if item.ownership in {"1", "2"} and item.participant not in participants:
                warnings.append(f"H010 linha {item.source_line} exige revisão de participante.")
    return SpedInventory(*header, units, products, participants, conversions, sections, warnings)


def select_section(sped: SpedInventory, inventory_date: date, reason: str):
    selected = [s for s in sped.sections if s.date == inventory_date and s.reason == reason]
    if len(selected) != 1:
        raise ValueError("Selecione uma única combinação de data e motivo H005.")
    return selected[0]


@dataclass(frozen=True)
class ReconciliationLine:
    code: str
    unit: str
    stock_quantity: Decimal
    sped_quantity: Decimal
    stock_total: Decimal
    sped_total: Decimal

    @property
    def quantity_difference(self):
        return self.stock_quantity - self.sped_quantity

    @property
    def value_difference(self):
        return self.stock_total - self.sped_total


def reconcile_sped(stock_rows, section: InventorySection, *, ownership=None):
    """Compara por código e unidade exatos. Não infere conversões ou notas."""
    if ownership is None:
        if any(item.ownership != "0" for item in section.items):
            raise ValueError("Selecione explicitamente os indicadores de propriedade.")
        ownership = {"0"}
    else:
        ownership = set(ownership)
        if not ownership or not ownership.issubset({"0", "1", "2"}):
            raise ValueError("Indicadores de propriedade inválidos.")
    stock, fiscal = {}, {}
    for row in stock_rows:
        if not row.code or not row.unit or row.quantity is None or row.total is None:
            raise ValueError("Estoque com código, unidade ou valores pendentes.")
        key = (row.code, row.unit)
        qty, total = stock.get(key, (ZERO, ZERO))
        stock[key] = qty + row.quantity, total + row.total
    for item in section.items:
        if item.ownership not in ownership:
            continue
        key = (item.code, item.unit)
        qty, total = fiscal.get(key, (ZERO, ZERO))
        fiscal[key] = qty + item.quantity, total + item.total
    return tuple(
        ReconciliationLine(code, unit, stock.get((code, unit), (ZERO, ZERO))[0],
                           fiscal.get((code, unit), (ZERO, ZERO))[0],
                           stock.get((code, unit), (ZERO, ZERO))[1],
                           fiscal.get((code, unit), (ZERO, ZERO))[1])
        for code, unit in sorted(stock.keys() | fiscal.keys())
    )
