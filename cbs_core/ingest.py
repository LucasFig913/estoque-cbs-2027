"""Leitura de inventário em memória, com posição e referências da origem."""

from __future__ import annotations

import csv
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

CENT = Decimal("0.01")
MAX_FILE = 20 * 1024 * 1024
MAX_UNPACKED = 120 * 1024 * 1024
MAX_ROWS = 75_000
MAX_COLUMNS = 256
DATE_TEXT = re.compile(r"\b(?:\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4})\b")


@dataclass
class InventoryRow:
    source_row: int
    sheet: str
    code: str
    description: str
    variation: str
    unit: str
    quantity: Decimal | None
    unit_cost: Decimal | None
    total: Decimal | None
    invoice_key: str
    group: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class InventoryImport:
    rows: list[InventoryRow]
    position_date: date | None
    total: Decimal
    warnings: list[str] = field(default_factory=list)


def _key(value: Any) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join(re.findall(r"[a-z0-9]+", normalized.encode("ascii", "ignore").decode()))


ALIASES = {
    "code": ("codigo", "cod", "sku", "codigo interno", "codigo do produto", "cod produto"),
    "description": ("descricao", "descricao produto", "produto", "item", "nome"),
    "variation": ("cor variacao", "cor", "variacao"),
    "unit": ("un", "und", "unidade", "unidade medida", "um"),
    "quantity": ("quantidade", "qtd", "qtde", "saldo", "saldo estoque", "quantidade em estoque"),
    "unit_cost": ("custo unitario", "custo un", "valor unitario", "custo medio"),
    "total": ("valor total", "total", "custo total", "valor estoque"),
    "invoice_key": ("chave da nf e", "chave nf e", "chave nfe", "chave de acesso"),
    "group": ("grupo", "categoria", "tipo"),
    "position_date": ("data inventario", "data do inventario", "data posicao"),
}


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, str):
        formatted_currency = value.lstrip().startswith("R$")
        value = re.sub(r"\s|R\$", "", value).strip()
        if "," in value:
            if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+),\d+", value):
                return None
            value = value.replace(".", "").replace(",", ".")
        elif (formatted_currency or value.count(".") > 1) and re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+", value):
            value = value.replace(".", "")
        elif not re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", value):
            return None
    try:
        result = Decimal(str(value))
        if result.is_finite() and abs(result) < Decimal("1e18") and (isinstance(value, Decimal) or result.as_tuple().exponent >= -24):
            return result
    except (InvalidOperation, ValueError):
        return None
    return None


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    matches = DATE_TEXT.findall(_text(value))
    for match in matches:
        for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(match, pattern).date()
            except ValueError:
                pass
    return None


def _csv(raw: bytes) -> list[list[Any]]:
    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = raw.decode("cp1252")
        except UnicodeDecodeError as error:
            raise ValueError("Codificação de CSV não reconhecida.") from error
    if "\x00" in decoded:
        raise ValueError("O CSV contém bytes nulos.")
    try:
        dialect = csv.Sniffer().sniff(decoded[:32_768], delimiters=";,\t|")
    except csv.Error:
        first = next((line for line in decoded.splitlines() if line.strip()), "")
        delimiter = max((";", ",", "\t", "|"), key=first.count)
        reader = csv.reader(StringIO(decoded), delimiter=delimiter, strict=True)
    else:
        reader = csv.reader(StringIO(decoded), dialect=dialect, strict=True)
    return _limited(reader)


def _limited(records) -> list[list[Any]]:
    result = []
    for index, row in enumerate(records, 1):
        if index > MAX_ROWS or len(row) > MAX_COLUMNS:
            raise ValueError("O arquivo excede o limite de linhas ou colunas.")
        result.append(list(row))
    return result


def _xlsx(raw: bytes, selected: str | None) -> dict[str, list[list[Any]]]:
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        with zipfile.ZipFile(BytesIO(raw)) as package:
            entries = package.infolist()
            if len(entries) > 1500 or sum(e.file_size for e in entries) > MAX_UNPACKED:
                raise ValueError("O XLSX excede o limite de descompactação.")
            if "[Content_Types].xml" not in package.namelist():
                raise ValueError("Estrutura XLSX inválida.")
        book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            names = book.sheetnames
            if selected and selected not in names:
                raise ValueError("Aba selecionada não encontrada.")
            available = {_key(n): n for n in names}
            inventory = available.get("inventario")
            memory = available.get("memoria de calculo")
            if inventory and memory and (not selected or selected == inventory):
                chosen = [inventory, memory]
            else:
                chosen = [selected] if selected else names[:25]
            result = {}
            for name in chosen:
                ws = book[name]
                if (ws.max_row or 0) > MAX_ROWS or (ws.max_column or 0) > MAX_COLUMNS:
                    raise ValueError(f"A aba {name} excede o limite de dimensões.")
                result[name] = _limited(ws.iter_rows(values_only=True))
            return result
        finally:
            book.close()
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, RuntimeError) as error:
        raise ValueError("Não foi possível ler o arquivo XLSX.") from error


def _xls(raw: bytes, selected: str | None) -> dict[str, list[list[Any]]]:
    import xlrd

    try:
        with xlrd.open_workbook(file_contents=raw, on_demand=True) as book:
            if selected and selected not in book.sheet_names():
                raise ValueError("Aba selecionada não encontrada.")
            names = [selected] if selected else book.sheet_names()[:25]
            result = {}
            for name in names:
                sheet = book.sheet_by_name(name)
                if sheet.nrows > MAX_ROWS or sheet.ncols > MAX_COLUMNS:
                    raise ValueError(f"A aba {name} excede o limite de dimensões.")
                rows = []
                for i in range(sheet.nrows):
                    cells = sheet.row(i)
                    rows.append([
                        xlrd.xldate_as_datetime(c.value, book.datemode)
                        if c.ctype == xlrd.XL_CELL_DATE else c.value
                        for c in cells
                    ])
                result[name] = rows
            return result
    except (xlrd.XLRDError, TypeError, OverflowError) as error:
        raise ValueError("Não foi possível ler o arquivo XLS.") from error


def _cell(row: list[Any], index: int | None) -> Any:
    return row[index] if index is not None and index < len(row) else None


def _is_control(*values: Any) -> bool:
    return any(
        re.match(r"^(?:sub\s*total|total(?: geral)?)(?:$|\s+(?:de|do|da|geral|inventario))", _key(v))
        for v in values
    )


def _identity(value: Any, label: str, warnings: list[str]) -> str:
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        warnings.append(f"{label} veio como número. Verifique zeros iniciais e precisão na fonte.")
        decimal = _decimal(value)
        return format(decimal, "f").split(".")[0] if decimal is not None and decimal == decimal.to_integral() else _text(value)
    return _text(value)


def _row(values: dict[str, Any], number: int, sheet: str) -> InventoryRow:
    warnings = []
    names = {"quantity": "Quantidade", "unit_cost": "Custo unitário", "total": "Valor total"}
    nums = {key: _decimal(values.get(key)) for key in names}
    for key, label in names.items():
        if _text(values.get(key)) and nums[key] is None:
            warnings.append(f"{label} inválido.")
    quantity, cost, declared = (nums[key] for key in names)
    if quantity is None:
        warnings.append("Quantidade ausente ou sem valor calculável.")
    elif quantity < 0:
        warnings.append("Quantidade negativa exige revisão.")
    if cost is not None and cost < 0:
        warnings.append("Custo unitário negativo exige revisão.")
    with localcontext() as context:
        context.prec = 70
        if cost is None and quantity is not None and quantity > 0 and declared is not None and not _text(values.get("unit_cost")):
            cost = declared / quantity
        result = _money(quantity * cost) if quantity is not None and cost is not None else None
        if declared is not None and result is not None and _money(declared) != result:
            warnings.append("O total calculado diverge do declarado.")
        total = result if result is not None else _money(declared) if declared is not None else None
    if total is None:
        warnings.append("Valor de estoque sem custo suficiente para cálculo.")
    code = _identity(values.get("code"), "Código", warnings)
    if not code:
        warnings.append("Código de produto ausente.")
    key = _identity(values.get("invoice_key"), "Chave da NF-e", warnings)
    if key and not re.fullmatch(r"\d{44}", key):
        warnings.append("A chave da NF-e exige conferência.")
    return InventoryRow(
        number, sheet, code, _text(values.get("description")), _text(values.get("variation")),
        _text(values.get("unit")), quantity, cost, total, key, _text(values.get("group")), warnings,
    )


def _fields(headers, mapping) -> dict[str, int]:
    normalized = [_key(h) for h in headers]
    fields = {}
    for field_name, defaults in ALIASES.items():
        explicit = (mapping or {}).get(field_name)
        if explicit:
            matches = [i for i, name in enumerate(normalized) if name == _key(explicit)]
        else:
            matches = [i for i, name in enumerate(normalized) if name in defaults]
        if len(matches) == 1:
            fields[field_name] = matches[0]
        elif explicit and len(matches) > 1:
            raise ValueError(f"O cabeçalho informado para {field_name} é repetido.")
    return fields


def _find_header(sheets, mapping):
    candidates = []
    for sheet, rows in sheets.items():
        for index, headers in enumerate(rows[:40]):
            fields = _fields(headers, mapping)
            if mapping and any(field not in fields for field, label in mapping.items() if label):
                continue
            if "code" in fields or "description" in fields:
                if "quantity" in fields:
                    score = len(fields) + len({"unit_cost", "total"} & fields.keys())
                    candidates.append((score, index, sheet, fields))
    if not candidates:
        raise ValueError("Informe colunas de quantidade e de código ou descrição.")
    candidates.sort(key=lambda candidate: (-candidate[0], candidate[1]))
    if any(x[0] == candidates[0][0] and x[2] != candidates[0][2] for x in candidates[1:]):
        raise ValueError("Mais de uma aba é compatível. Selecione a aba de inventário.")
    _, index, sheet, fields = candidates[0]
    return index, sheet, fields


def _seq(value: Any) -> int | None:
    d = _decimal(value)
    return int(d) if d is not None and d > 0 and d == d.to_integral() else None


def _profile(sheets: dict[str, list[list[Any]]], mapping):
    names = {_key(n): n for n in sheets}
    if mapping or not {"inventario", "memoria de calculo"}.issubset(names):
        return None
    sn = names["inventario"]
    mn = names["memoria de calculo"]
    main, memory = sheets[sn], sheets[mn]
    if len(main) < 5 or len(memory) < 5:
        return None
    if _key(_cell(main[4], 1)) != "codigo" or _key(_cell(memory[4], 4)) != "quantidade base":
        return None
    src = {seq: record for record in memory[5:] if (seq := _seq(_cell(record, 0))) is not None}
    counts = Counter(seq for record in memory[5:] if (seq := _seq(_cell(record, 0))) is not None)
    invent_counts = Counter(seq for record in main[5:] if (seq := _seq(_cell(record, 0))) is not None)
    refs = ("code", "description", "variation", "ncm", "unit", "quantity", "unit_cost", "total",
            "invoice", "issued", "registered", "supplier", "supplier_id", "invoice_key", "group")
    positions: dict[tuple, list[tuple[InventoryRow, Decimal]]] = {}
    items = []
    skipped = 0
    for i, record in enumerate(main[5:], 6):
        seq = _seq(_cell(record, 0))
        values = {label: _cell(record, j) for j, label in enumerate(refs, 1)}
        if seq is None:
            has_identity = any(_text(values[k]) for k in ("code", "description"))
            has_amount = any(_text(values[k]) for k in ("quantity", "unit_cost", "total"))
            if has_identity and has_amount and not _is_control(values["code"], values["description"]):
                item = _row(values, i, sn)
                item.warnings.append("Sequencial inválido ou ausente. Vínculo entre abas exige revisão.")
                items.append(item)
                continue
            skipped += int(any(_text(v) for v in record))
            continue
        aux = src.get(seq)
        notices = []
        qcap = None
        factor = item_value = qnf = None
        if aux is None or counts[seq] != 1 or invent_counts[seq] != 1:
            notices.append("Sequencial ausente ou repetido. Vínculo entre abas exige revisão.")
        elif any(_key(_cell(record, x)) != _key(_cell(aux, y)) for x, y in ((2, 1), (3, 2), (5, 3))):
            notices.append("Descrição, variação ou unidade divergem entre as abas.")
        else:
            base, added, removed = (_decimal(_cell(aux, k)) for k in (4, 5, 6))
            if base is not None and all(num is not None or not _text(_cell(aux, n)) for num, n in ((added, 5), (removed, 6))):
                quantity = base + (added or Decimal(0)) - (removed or Decimal(0))
                original_quantity = _decimal(values["quantity"])
                if original_quantity is not None and abs(original_quantity - quantity) > Decimal("0.000000000001"):
                    notices.append("A quantidade do inventário diverge da composição na memória.")
                values["quantity"] = quantity
            else:
                notices.append("Composição da quantidade insuficiente.")
            item_value, qnf, factor = (_decimal(_cell(aux, k)) for k in (9, 10, 11))
            if item_value is not None and qnf is not None and qnf > 0 and factor is not None and factor > 0:
                values["unit_cost"] = item_value / qnf / factor
                qcap = qnf * factor
            else:
                values["unit_cost"] = _cell(aux, 12)
                notices.append("Custo sem composição demonstrada.")
            reference_qty = _decimal(values["quantity"])
            if reference_qty is not None:
                if qcap is not None and reference_qty > qcap:
                    notices.append("Quantidade superior à compra de referência após conversão.")
                doc_qty = _decimal(_cell(aux, 13))
                if doc_qty is not None and reference_qty > doc_qty:
                    notices.append("Quantidade superior ao total auxiliar de cobertura.")
        item = _row(values, i, sn)
        item.warnings.extend(notices)
        items.append(item)
        if qcap is not None and item.quantity is not None and item.invoice_key:
            candidates = positions.setdefault((item.invoice_key, _key(item.unit), item_value, qnf, factor), [])
            candidates.append((item, qcap))
    for records in positions.values():
        if len(records) < 2:
            continue
        cap = records[0][1]
        if sum((record.quantity for record, _ in records), Decimal(0)) > cap:
            for item, _ in records:
                item.warnings.append("Mais de uma linha usa a mesma referência. Conferir o nItem no XML.")
    header_dates = [d for d in (_date(v) for r in main[:4] for v in r) if d]
    notices = [f"{skipped} linhas de cabeçalho interno, notas ou controle ficaram fora do saldo."] if skipped else []
    return items, header_dates[:1], notices


def parse_inventory(
    data: bytes, filename: str, *, mapping: dict[str, str] | None = None,
    sheet: str | None = None, position_date: str | date | None = None,
) -> InventoryImport:
    if len(data) > MAX_FILE or not data:
        raise ValueError("Envie um arquivo com conteúdo de até 20 MB.")
    suffix = Path(filename).suffix.casefold()
    try:
        if suffix == ".csv":
            sheets = {"CSV": _csv(data)}
        elif suffix == ".xlsx":
            sheets = _xlsx(data, sheet)
        elif suffix == ".xls":
            sheets = _xls(data, sheet)
        else:
            raise ValueError("Use um arquivo XLSX, XLS ou CSV.")
    except (csv.Error, SyntaxError, InvalidOperation, UnicodeError, zipfile.BadZipFile) as error:
        raise ValueError("O arquivo contém dados inválidos ou está corrompido.") from error

    with localcontext() as context:
        context.prec = 70
        profile = _profile(sheets, mapping)
        if profile:
            items, dates, warnings = profile
        else:
            index, selected, fields = _find_header(sheets, mapping)
            rows = sheets[selected]
            items = []
            dates = [d for d in (_date(v) for r in rows[:index] for v in r) if d][:1]
            warnings = []
            controls = []
            unrecognized = 0
            for number, cells in enumerate(rows[index + 1:], index + 2):
                values = {k: _cell(cells, j) for k, j in fields.items()}
                if not any(_text(v) for v in cells):
                    continue
                if _is_control(values.get("code"), values.get("description"), _cell(cells, 0)):
                    control_label = [_key(values.get("code")), _key(values.get("description")), _key(_cell(cells, 0))]
                    if "total geral" in control_label or "total" in control_label:
                        total = _decimal(values.get("total"))
                        if total is not None:
                            controls.append((number, _money(total)))
                    continue
                if not any(_text(values.get(k)) for k in ("code", "description", "quantity", "total")):
                    unrecognized += 1
                    continue
                if declared_date := _date(values.get("position_date")):
                    dates.append(declared_date)
                items.append(_row(values, number, selected))
            if unrecognized:
                warnings.append(f"{unrecognized} linhas sem campos de inventário ficaram fora da soma.")
            for number, control in controls:
                total = sum((row.total for row in items if row.total is not None), Decimal(0))
                if total != control:
                    warnings.append(f"O total de controle da linha {number} diverge do valor calculado.")
        if not items:
            raise ValueError("Nenhum item de estoque foi identificado.")
        observed = set(dates)
        supplied = _date(position_date)
        if position_date and supplied is None:
            raise ValueError("A data da posição informada é inválida.")
        if len(observed) > 1:
            raise ValueError("O arquivo contém mais de uma data de posição.")
        original = next(iter(observed), None)
        if original and supplied and original != supplied:
            raise ValueError("A data informada diverge da posição indicada na planilha.")
        current = original or supplied
        if filename_date := _date(filename):
            if current and current != filename_date:
                warnings.append("A data no nome do arquivo diverge da posição informada.")
        if current is None:
            warnings.append("Data da posição ausente. Fechamento fiscal indisponível.")
        if any(item.total is None for item in items):
            warnings.append("O total inclui somente linhas com valor mensurável.")
        total = sum((item.total for item in items if item.total is not None), Decimal(0))
    return InventoryImport(items, current, total, warnings)
