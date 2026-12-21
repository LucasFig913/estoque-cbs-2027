import unittest
from decimal import Decimal as D

from cbs_core.allocation import StockItem, InvoiceItem, Link, allocate


class AllocationTests(unittest.TestCase):
    def test_shared_invoice_conservation(self):
        result = allocate([StockItem("a", 4), StockItem("b", 5)],
                          [InvoiceItem("doc:1", 7)],
                          [Link("a", "doc:1", 4, "vínculo"), Link("b", "doc:1", 3, "vínculo")])
        self.assertEqual(len(result.allocations), 2)
        self.assertEqual(result.pending, {"b": D(2)})
        self.assertEqual(result.remaining_invoice, {"doc:1": D(0)})

    def test_overclaim_is_pending(self):
        result = allocate([StockItem("a", 4), StockItem("b", 4)], [InvoiceItem("doc:1", 7)],
                          [Link("a", "doc:1", 4, "vínculo"), Link("b", "doc:1", 4, "vínculo")])
        self.assertEqual(result.allocations, ())
        self.assertEqual(result.pending, {"a": D(4), "b": D(4)})
        self.assertEqual(result.remaining_invoice["doc:1"], D(7))

    def test_no_inference_and_duplicates(self):
        result = allocate([StockItem("a", 5)], [InvoiceItem("doc:1", 5)], [])
        self.assertEqual(result.pending, {"a": D(5)})
        result = allocate([StockItem("a", 5)], [InvoiceItem("doc:1", 5)],
                          [Link("a", "doc:1", 2, ""), Link("a", "missing", 2, "vínculo")])
        self.assertEqual(result.allocations, ())
        result = allocate([StockItem("a", 5)], [InvoiceItem("doc:1", 5)],
                          [Link("a", "doc:1", 2, "vínculo"), Link("a", "doc:1", 2, "vínculo")])
        self.assertEqual(result.allocations, ())

    def test_duplicate_invoice_keys_rejected(self):
        with self.assertRaises(ValueError):
            allocate([], [InvoiceItem("doc:1", 1), InvoiceItem("doc:1", 2)], [])


if __name__ == "__main__":
    unittest.main()
