from datetime import date
from decimal import Decimal
from io import BytesIO
import unittest
from zipfile import ZipFile

from openpyxl import Workbook

from cbs_core.ingest import parse_inventory


class InventoryTests(unittest.TestCase):
    def test_csv_preserves_codes_and_tracks_missing_cost(self):
        content = (
            "Código;Descrição;Quantidade;Custo unitário;Valor total\n"
            "0001;Peça;2;1.000,25;2.000,50\n"
            "0002;Peça de reposição;0;2,50;0,00\n"
            "0003;Insumo;3;;\n"
            "Total geral;;;;2.000,50\n"
        ).encode("cp1252")
        result = parse_inventory(content, "estoque.csv", position_date="2026-12-31")
        self.assertEqual([row.code for row in result.rows], ["0001", "0002", "0003"])
        self.assertEqual(result.rows[1].quantity, Decimal(0))
        self.assertIsNone(result.rows[2].total)
        self.assertEqual(result.total, Decimal("2000.50"))
        self.assertEqual(result.position_date, date(2026, 12, 31))

    def test_two_sheets_pair_by_sequence_and_reconstruct_without_cached_formulas(self):
        workbook = Workbook()
        main = workbook.active
        main.title = "Inventario"
        aux = workbook.create_sheet("Memoria de calculo")
        main["A1"] = "Posição de 30/11/2026"
        main["B5"] = "Código"
        aux["E5"] = "Quantidade base"
        for i, seq in enumerate([3, 2], 6):
            values = [seq, "0066", "Item", str(seq), None, "un", "=0", "=0", "=0"]
            for j, value in enumerate(values, 1):
                main.cell(i, j, value)
        for i, seq in enumerate([2, 3], 6):
            values = [seq, "Item", str(seq), "un", seq, None, None, "=0", None, 1, 3, 2, "=0", 0]
            for j, value in enumerate(values, 1):
                aux.cell(i, j, value)
        generated = BytesIO()
        workbook.save(generated)
        result = parse_inventory(generated.getvalue(), "estoque.xlsx")
        self.assertEqual([row.quantity for row in result.rows], [Decimal(3), Decimal(2)])
        self.assertEqual(result.total, Decimal("0.83"))
        self.assertTrue(all("Custo unitário inválido." not in row.warnings for row in result.rows))
        self.assertTrue(all("Quantidade superior ao total auxiliar de cobertura." in row.warnings for row in result.rows))
        self.assertEqual(result.position_date, date(2026, 11, 30))
        with self.assertRaisesRegex(ValueError, "diverge"):
            parse_inventory(generated.getvalue(), "estoque.xlsx", position_date="2026-12-31")

    def test_mapping_and_rejection(self):
        data = b"Referencia;Produto;Unidades;Custo total\n0001;Item;2;2,06\n"
        result = parse_inventory(data, "a.csv", mapping={"code": "Referencia", "quantity": "Unidades"})
        self.assertEqual(result.rows[0].unit_cost, Decimal("1.03"))
        with self.assertRaises(ValueError):
            parse_inventory(data, "a.csv", mapping={"code": "Inexistente", "quantity": "Unidades"})
        faux = BytesIO()
        with ZipFile(faux, "w") as package:
            package.writestr("readme.txt", "arquivo sem planilha")
        with self.assertRaises(ValueError):
            parse_inventory(faux.getvalue(), "a.xlsx")
