import unittest
from datetime import date
from decimal import Decimal as D

from cbs_core.movements import (StockKey, Snapshot, Movement, import_movements_csv,
                                reconcile_movements)


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.a = StockKey("A", "SKU", "azul", "UN")
        self.b = StockKey("B", "SKU", "azul", "UN")
        self.start = date(2026, 11, 30)
        self.end = date(2026, 12, 31)
        self.day = date(2026, 12, 15)

    def test_window_dedup_and_transfer(self):
        entry = Movement(self.day, "e", "entrada", self.a, D(3))
        moves = [Movement(self.start, "old", "entrada", self.a, D(99)), entry, entry,
                 Movement(self.day, "t1", "transferencia_saida", self.a, D(4), "T"),
                 Movement(self.day, "t2", "transferencia_entrada", self.b, D(4), "T"),
                 Movement(date(2027, 1, 1), "future", "saida", self.b, D(1))]
        rows = reconcile_movements(Snapshot(self.start, {self.a: D(10), self.b: D(0)}), moves,
                                   Snapshot(self.end, {self.a: D(9), self.b: D(3)}))
        self.assertEqual([r.expected for r in rows], [D(9), D(4)])
        self.assertEqual([r.difference for r in rows], [D(0), D(-1)])
        self.assertEqual([r.status for r in rows], ["conciliado", "divergente"])
        self.assertEqual(sum(r.expected for r in rows), D(13))

    def test_conflicting_id_and_transfer(self):
        prior, final = Snapshot(self.start, {}), Snapshot(self.end, {})
        with self.assertRaises(ValueError):
            reconcile_movements(prior, [Movement(self.day, "x", "entrada", self.a, D(1)),
                                        Movement(self.day, "x", "entrada", self.a, D(2))], final)
        with self.assertRaises(ValueError):
            reconcile_movements(prior, [Movement(self.day, "x", "transferencia_saida", self.a, D(1), "T")], final)
        with self.assertRaises(ValueError):
            reconcile_movements(prior, [Movement(self.day, "x", "transferencia_saida", self.a, D(1), "T"),
                                        Movement(self.day, "y", "transferencia_entrada", self.b, D(2), "T")], final)

    def test_missing_count_and_negative_balance(self):
        rows = reconcile_movements(Snapshot(self.start, {self.a: D(1)}),
                 [Movement(self.day, "s", "saida", self.a, D(2))], Snapshot(self.end, {}))
        self.assertEqual(rows[0].status, "sem_contagem")
        rows = reconcile_movements(Snapshot(self.start, {self.a: D(1)}),
                 [Movement(self.day, "s", "saida", self.a, D(2))], Snapshot(self.end, {self.a: D(0)}))
        self.assertEqual(rows[0].status, "saldo_negativo")

    def test_csv_contract(self):
        csv = ("date,id,kind,establishment,product,variant,unit,quantity,transfer_id\n"
               "2026-12-15,e,entrada,A,SKU,azul,UN,1.25,\n")
        moves = import_movements_csv(csv)
        self.assertEqual(moves[0].quantity, D("1.25"))
        with self.assertRaises(ValueError):
            import_movements_csv(csv.replace("1.25", "1,25"))
        with self.assertRaises(ValueError):
            import_movements_csv(csv.replace("entrada", "producao"))


if __name__ == "__main__":
    unittest.main()
