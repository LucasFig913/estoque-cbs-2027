import unittest
from decimal import Decimal as D

from cbs_core.fiscal import (FiscalRow, ImportComponents, evaluate_row, summarize,
                             installment_schedule, installment_difference, reversal_amount, project_domestic_f150)


def national(id, amount, **kwargs):
    return FiscalRow(id, D(amount), origin="nacional", regime="cumulativo",
                     previously_credited=False, forbidden=False, evidence="documento revisado", **kwargs)


class FiscalTests(unittest.TestCase):
    def test_inventory_and_pending(self):
        rows = [national("A", "450000"),
                FiscalRow("B", D("150000"), forbidden=True, evidence="vedação comprovada")]
        summary = summarize(rows)
        self.assertEqual((summary.eligible_base, summary.excluded_base, summary.credit),
                         (D("450000"), D("150000"), D("41625")))
        self.assertTrue(summary.f150_allowed)
        rows = [national("A", "390000"), rows[1], FiscalRow("C", D("60000"))]
        summary = summarize(rows)
        self.assertEqual((summary.pending_base, summary.credit), (D("60000"), D("36075")))
        self.assertFalse(summary.f150_allowed)

    def test_mixed(self):
        row = FiscalRow("M", D("120000"), origin="nacional", regime="misto",
                        eligible_fraction=D(".30"), previously_credited=False,
                        forbidden=False, evidence="proporção comprovada")
        result = evaluate_row(row)
        self.assertEqual((result.eligible_base, result.excluded_base, result.credit),
                         (D("36000"), D("84000"), D("3330")))
        self.assertEqual(result.status, "parcial")

    def test_import(self):
        row = FiscalRow("I", D("10000"), origin="importacao_direta", regime="art_381_confirmado",
                        previously_credited=False, forbidden=False, direct_import_proof=True,
                        import_components=ImportComponents(D("210"), D("1065"), D("100")),
                        evidence="declaração e apuração")
        self.assertEqual(evaluate_row(row).credit, D("1175"))
        self.assertEqual(evaluate_row(FiscalRow("I", D("10000"), origin="importacao_direta", regime="art_381_confirmado",
                        previously_credited=False, forbidden=False, evidence="nota")).status, "pendente")

    def test_reversal_and_schedule(self):
        self.assertEqual(reversal_amount("1200", "1200", "111"), D("111"))
        self.assertEqual(reversal_amount("1200", "1200", "111", "111"), D("0"))
        schedule = installment_schedule("111")
        self.assertEqual(len(schedule), 12)
        self.assertEqual(sum(schedule), D("111"))
        self.assertEqual(installment_schedule("1175"), (D("97.92"),) * 12)
        self.assertEqual(installment_difference("1175"), D("0.04"))
        self.assertEqual(installment_difference("0.01"), D("-0.01"))

    def test_unknown_and_special_regimes(self):
        self.assertEqual(evaluate_row(FiscalRow("x", D("1"), origin="nacional",
                                              regime="cumulativo", evidence="nota")).status, "pendente")
        for regime in ("monofasico", "simples", "desconhecido"):
            row = FiscalRow("x", D("1"), origin="nacional", regime=regime,
                            previously_credited=False, forbidden=False, evidence="nota")
            self.assertEqual(evaluate_row(row).status, "pendente")
        self.assertEqual(evaluate_row(national("x", "100", review_required=True)).status, "pendente")

    def test_f150_homogeneous_projection(self):
        projection = project_domestic_f150([national("A", "450000")], "grupo nacional")
        self.assertTrue(projection.allowed)
        self.assertEqual(projection.monthly_base, D("37500.00"))
        self.assertEqual(projection.monthly_pis, D("618.75"))
        self.assertEqual(projection.monthly_cofins, D("2850.00"))
        self.assertEqual(projection.projected_1980, D("41625.00"))
        small = project_domestic_f150([national("A", "1")], "grupo")
        self.assertNotEqual(small.difference, D(0))
        self.assertFalse(project_domestic_f150([national("A", "1"), FiscalRow("B", D(1))], "grupo").allowed)
        self.assertFalse(project_domestic_f150([national("A", "1")], "").allowed)
        mixed = FiscalRow("M", D(1), origin="nacional", regime="misto", eligible_fraction=D(".3"),
                          previously_credited=False, forbidden=False, evidence="revisado")
        self.assertFalse(project_domestic_f150([national("A", "1"), mixed], "grupo").allowed)

    def test_import_requires_hypothesis(self):
        row = FiscalRow("I", D("100"), origin="importacao_direta", direct_import_proof=True,
                        import_components=ImportComponents(D(1), D(2)),
                        previously_credited=False, forbidden=False, evidence="documento")
        self.assertEqual(evaluate_row(row).status, "pendente")

    def test_validation(self):
        with self.assertRaises(ValueError):
            evaluate_row(national("x", "-1"))
        with self.assertRaises(ValueError):
            summarize([national("x", "1"), national("x", "2")])
        with self.assertRaises(ValueError):
            evaluate_row(national("x", "1", eligible_fraction=D("1.1")))
        with self.assertRaises(ValueError):
            reversal_amount("2", "1", "1")


if __name__ == "__main__":
    unittest.main()
