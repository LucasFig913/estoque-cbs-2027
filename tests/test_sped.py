import unittest
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from cbs_core.sped import parse_sped, select_section, reconcile_sped


def fixture():
    return ("|0000|019|0|01012026|31012026|Empresa|00000000000000||PE|1||1|||A|1|\n"
            "|0190|UN|Unidade|\n"
            "|0150|P1|Participante|1058|123||||||| |\n"
            "|0200|A|Produto|| |UN|00|12345678|\n"
            "|0220|CX|12|\n"
            "|H001|0|\n"
            "|H005|31122025|10,00|01|\n"
            "|H010|A|UN|2|5,000000|10,00|0|||||10,00|\n"
            "|H005|31122025|5,00|02|\n"
            "|H010|A|UN|1|5|5,00|1|P1|\n"
            "|H990|7|\n").encode()


class SpedTests(unittest.TestCase):
    def test_parse_select_and_reconcile(self):
        sped = parse_sped(fixture())
        self.assertEqual(sped.cnpj, "00000000000000")
        self.assertEqual(sped.conversions[("A", "CX")].factor, D(12))
        self.assertEqual(sped.sections[0].difference, D(0))
        section = select_section(sped, date(2025, 12, 31), "01")
        rows = [SimpleNamespace(code="A", unit="UN", quantity=D(3), total=D(15))]
        result = reconcile_sped(rows, section)
        self.assertEqual(result[0].quantity_difference, D(1))
        self.assertEqual(result[0].value_difference, D(5))
        third_party = select_section(sped, date(2025, 12, 31), "02")
        with self.assertRaises(ValueError):
            reconcile_sped(rows, third_party)
        self.assertEqual(reconcile_sped(rows, third_party, ownership={"1"})[0].value_difference, D(10))

    def test_reject_invalid_and_report_total_difference(self):
        with self.assertRaises(ValueError):
            parse_sped(fixture().replace(b"00000000000000", b"123"))
        with self.assertRaises(ValueError):
            parse_sped(fixture().replace(b"|H005|31122025|10,00|01|", b"|H005|31122025|10.00|01|"))
        sped = parse_sped(fixture().replace(b"|10,00|01|", b"|11,00|01|"))
        self.assertEqual(sped.sections[0].difference, D(-1))
        self.assertTrue(sped.warnings)
        with self.assertRaises(ValueError):
            select_section(sped, date(2026, 1, 1), "01")
        with self.assertRaises(ValueError):
            parse_sped(fixture().replace(b"|H001|0|", b"|H001|0|\n|H010|A|UN|2|5|10|0|"))


if __name__ == "__main__":
    unittest.main()
