"""Alocação conservadora por vínculo documental explícito e quantidade."""
from dataclasses import dataclass
from decimal import Decimal
from .fiscal import decimal, ZERO


@dataclass(frozen=True)
class StockItem:
    id: str
    quantity: Decimal


@dataclass(frozen=True)
class InvoiceItem:
    # Chave deve identificar documento e nItem, por exemplo chave de acesso + nItem.
    key: str
    quantity: Decimal


@dataclass(frozen=True)
class Link:
    stock_id: str
    invoice_key: str
    quantity: Decimal
    evidence: str


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple
    pending: dict
    remaining_invoice: dict


def allocate(stocks, invoices, links):
    stocks, invoices, links = list(stocks), list(invoices), list(links)
    stock_qty = {s.id: decimal(s.quantity) for s in stocks}
    invoice_qty = {i.key: decimal(i.quantity) for i in invoices}
    if len(stock_qty) != len(stocks) or len(invoice_qty) != len(invoices):
        raise ValueError("Identificadores duplicados")
    if any(not k for k in stock_qty) or any(not k for k in invoice_qty):
        raise ValueError("Identificadores vazios")
    valid = []
    for link in links:
        qty = decimal(link.quantity)
        if link.stock_id not in stock_qty:
            raise ValueError("Estoque do vínculo inexistente")
        if qty and link.invoice_key in invoice_qty and link.evidence.strip():
            valid.append((link, qty))
    by_stock, by_invoice, pairs = {}, {}, set()
    duplicates = set()
    for link, qty in valid:
        by_stock[link.stock_id] = by_stock.get(link.stock_id, ZERO) + qty
        by_invoice[link.invoice_key] = by_invoice.get(link.invoice_key, ZERO) + qty
        pair = (link.stock_id, link.invoice_key)
        if pair in pairs:
            duplicates.add(pair)
        pairs.add(pair)
    # Conflitos são encaminhados integralmente para revisão.
    bad_stocks = {k for k, v in by_stock.items() if v > stock_qty[k]}
    bad_invoices = {k for k, v in by_invoice.items() if v > invoice_qty[k]}
    allocations = []
    remaining_stock = dict(stock_qty)
    remaining_invoice = dict(invoice_qty)
    for link, qty in valid:
        if (link.stock_id in bad_stocks or link.invoice_key in bad_invoices
                or (link.stock_id, link.invoice_key) in duplicates):
            continue
        allocations.append(link)
        remaining_stock[link.stock_id] -= qty
        remaining_invoice[link.invoice_key] -= qty
    return AllocationResult(tuple(allocations),
                            {k: v for k, v in remaining_stock.items() if v},
                            remaining_invoice)
