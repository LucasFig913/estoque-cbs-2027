"""Consultas locais somente leitura para Bloco H e movimentos físicos."""
import sys

sys.dont_write_bytecode = True

import argparse
import csv
import json
import re
from dataclasses import asdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .movements import Snapshot, StockKey, import_movements_csv, reconcile_movements
from .sped import MAX_BYTES, parse_sped, select_section


def iso_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use data ISO AAAA-MM-DD.") from error


def snapshot(path, position_date, delimiter):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=delimiter)
        fields = {"establishment", "product", "variant", "unit", "quantity"}
        if not reader.fieldnames or set(reader.fieldnames) != fields or len(reader.fieldnames) != len(fields):
            raise ValueError("Cabeçalho de posição incompatível com o contrato.")
        quantities = {}
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Colunas inválidas na posição.")
            row = {key: value.strip() for key, value in row.items()}
            key = StockKey(row["establishment"], row["product"], row["variant"], row["unit"])
            if key in quantities:
                raise ValueError("Chave de posição duplicada.")
            if not re.fullmatch(r"\d+(?:\.\d+)?", row["quantity"]):
                raise ValueError("Quantidade de posição inválida.")
            quantities[key] = Decimal(row["quantity"])
    return Snapshot(position_date, quantities)


def json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Tipo não serializável {type(value).__name__}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Consultas locais somente leitura. Saída JSON no terminal.")
    commands = parser.add_subparsers(dest="command", required=True)
    h = commands.add_parser("bloco-h", help="Consultar uma seção H005/H010 de EFD ICMS/IPI.")
    h.add_argument("arquivo", help="Arquivo texto EFD.")
    h.add_argument("--data", required=True, type=iso_date, help="Data do inventário AAAA-MM-DD.")
    h.add_argument("--motivo", required=True, choices=["01", "02", "03", "04", "05", "06"])
    m = commands.add_parser("movimentos", help="Conciliar posições e movimentos CSV normalizados.")
    m.add_argument("--anterior", required=True, help="CSV da posição anterior.")
    m.add_argument("--data-anterior", required=True, type=iso_date)
    m.add_argument("--movimentos", required=True, help="CSV de movimentos normalizados.")
    m.add_argument("--contagem", required=True, help="CSV da contagem física final.")
    m.add_argument("--data-final", required=True, type=iso_date)
    m.add_argument("--delimitador", choices=[",", ";"], default=",", help="Separador dos CSV.")
    args = parser.parse_args(argv)
    try:
        if args.command == "bloco-h":
            with Path(args.arquivo).open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            sped = parse_sped(data)
            section = select_section(sped, args.data, args.motivo)
            output = {"versao": sped.version, "periodo_inicio": sped.start, "periodo_fim": sped.end,
                      "data": section.date, "motivo": section.reason,
                      "total_declarado": section.declared_total, "total_itens": section.item_total,
                      "diferenca": section.difference, "quantidade_registros": len(section.items),
                      "avisos": sped.warnings}
        else:
            prior = snapshot(args.anterior, args.data_anterior, args.delimitador)
            final = snapshot(args.contagem, args.data_final, args.delimitador)
            content = Path(args.movimentos).read_text(encoding="utf-8-sig")
            moves = import_movements_csv(content, delimiter=args.delimitador)
            results = reconcile_movements(prior, moves, final)
            output = {"data_anterior": prior.date, "data_final": final.date,
                      "resultados": [asdict(result) for result in results]}
        print(json.dumps(output, ensure_ascii=False, indent=2, default=json_value))
    except (OSError, UnicodeError, ValueError, InvalidOperation, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
