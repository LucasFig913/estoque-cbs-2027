import hashlib
from pathlib import Path
from decimal import Decimal
from django.db import transaction
from django.db.models import Max
from django.core.files.base import ContentFile
from defusedxml import ElementTree
from cbs_core.ingest import parse_inventory
from cbs_core.fiscal import FiscalRow, ImportComponents, evaluate_row
from cbs_core.allocation import StockItem, InvoiceItem, Link, allocate
from .models import (InventoryBatch, InventoryItem, Establishment, FiscalDocument,
                     DocumentItem, AllocationLink, AuditEvent)

MAX_UPLOAD = 20 * 1024 * 1024


def audit(user, company, action, obj, details=None):
    AuditEvent.objects.create(company=company, actor=user, action=action,
                              object_ref=f"{obj.__class__.__name__}:{obj.pk}", details=details or {})


def read_upload(upload, extensions):
    name = Path(upload.name.replace("\\", "/")).name[:255]
    if Path(name).suffix.lower() not in extensions:
        raise ValueError("Formato de arquivo não permitido.")
    if upload.size > MAX_UPLOAD:
        raise ValueError("O arquivo excede 20 MB.")
    data = upload.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD or not data:
        raise ValueError("Arquivo vazio ou acima de 20 MB.")
    return name, data, hashlib.sha256(data).hexdigest()


def import_inventory(establishment, user, upload, position_date=None, mapping=None, sheet=None):
    name, data, digest = read_upload(upload, {".csv", ".xlsx", ".xls"})
    parsed = parse_inventory(data, name, mapping=mapping, sheet=sheet,
                             position_date=position_date.isoformat() if position_date else None)
    position = position_date or parsed.position_date
    if not position:
        raise ValueError("Informe a data da posição do estoque.")
    if abs(parsed.total) >= Decimal("1e20") or any(
            v is not None and abs(v) >= Decimal("1e20")
            for r in parsed.rows for v in (r.quantity, r.unit_cost, r.total)):
        raise ValueError("Valores excedem a capacidade numérica do sistema.")
    stored = None
    try:
        with transaction.atomic():
            Establishment.objects.select_for_update().get(pk=establishment.pk)
            existing = InventoryBatch.objects.filter(establishment=establishment, position_date=position, sha256=digest).first()
            if existing:
                return existing, False
            version = (InventoryBatch.objects.filter(establishment=establishment, position_date=position)
                       .aggregate(v=Max("version"))["v"] or 0) + 1
            batch = InventoryBatch(establishment=establishment, position_date=position, version=version,
                sha256=digest, filename=name, warnings=parsed.warnings, total=parsed.total, created_by=user)
            batch.original.save(name, ContentFile(data), save=False)
            stored = batch.original
            batch.save()
            InventoryItem.objects.bulk_create([InventoryItem(batch=batch, source_row=r.source_row, sheet=r.sheet,
                code=r.code, description=r.description, variation=r.variation, unit=r.unit,
                quantity=r.quantity, unit_cost=r.unit_cost, total=r.total, invoice_key=r.invoice_key,
                group=r.group, warnings=r.warnings,
                source_values={k: str(v) if v is not None else None for k, v in
                    {"quantity": r.quantity, "unit_cost": r.unit_cost, "total": r.total}.items()}) for r in parsed.rows])
            audit(user, establishment.company, "estoque_importado", batch, {"sha256": digest, "versao": version})
            return batch, True
    except Exception:
        if stored and stored.name:
            stored.storage.delete(stored.name)
        raise


def parse_nfe(data, cnpj):
    try:
        root = ElementTree.fromstring(data)
    except Exception as exc:
        raise ValueError("XML inválido ou inseguro.") from exc
    ns = {"n": "http://www.portalfiscal.inf.br/nfe"}
    info = root if root.tag == "{http://www.portalfiscal.inf.br/nfe}infNFe" else root.find(".//n:infNFe", ns)
    if info is None:
        raise ValueError("XML sem NF-e reconhecida.")
    if not info.get("Id", "").startswith("NFe"):
        raise ValueError("Identificador da NF-e inválido.")
    key = info.get("Id", "").removeprefix("NFe")
    if len(key) != 44 or not key.isascii() or not key.isdigit():
        raise ValueError("Chave de acesso inválida.")
    recipient = info.findtext("n:dest/n:CNPJ", default="", namespaces=ns)
    if recipient.upper() != cnpj.upper():
        raise ValueError("O CNPJ destinatário deve corresponder ao estabelecimento.")
    protocol = root.findtext(".//n:protNFe/n:infProt/n:chNFe", default="", namespaces=ns)
    status = root.findtext(".//n:protNFe/n:infProt/n:cStat", default="", namespaces=ns)
    authorized = protocol == key and status in {"100", "150"}
    rows = []
    seen = set()
    from cbs_core.fiscal import decimal
    for det in info.findall("n:det", ns):
        number = det.get("nItem", "")
        prod = det.find("n:prod", ns)
        if (not number.isascii() or not number.isdigit() or str(int(number)) != number
                or not 1 <= int(number) <= 990 or number in seen or prod is None):
            raise ValueError("Item fiscal inválido ou duplicado.")
        seen.add(number)
        try:
            quantity = decimal(prod.findtext("n:qCom", default="", namespaces=ns))
            if quantity <= 0:
                raise ValueError()
        except Exception as exc:
            raise ValueError("Quantidade fiscal inválida.") from exc
        rows.append({"number": number, "code": prod.findtext("n:cProd", default="", namespaces=ns),
            "description": prod.findtext("n:xProd", default="", namespaces=ns),
            "quantity": quantity, "data": {"unit": prod.findtext("n:uCom", default="", namespaces=ns),
                "total": prod.findtext("n:vProd", default="", namespaces=ns)}})
    if not rows:
        raise ValueError("NF-e sem itens.")
    return key, authorized, rows


def import_document(establishment, user, upload):
    name, data, digest = read_upload(upload, {".xml"})
    key, authorized, rows = parse_nfe(data, establishment.cnpj)
    stored = None
    try:
        with transaction.atomic():
            Establishment.objects.select_for_update().get(pk=establishment.pk)
            existing = FiscalDocument.objects.filter(establishment=establishment, sha256=digest).first()
            if existing:
                return existing, False
            version = (FiscalDocument.objects.filter(establishment=establishment, access_key=key)
                       .aggregate(v=Max("version"))["v"] or 0) + 1
            doc = FiscalDocument(establishment=establishment, access_key=key, version=version,
                sha256=digest, filename=name, created_by=user, data={"protocolo_autorizacao": authorized})
            doc.original.save(name, ContentFile(data), save=False)
            stored = doc.original
            doc.save()
            DocumentItem.objects.bulk_create([DocumentItem(document=doc, **row) for row in rows])
            audit(user, establishment.company, "xml_importado", doc, {"sha256": digest, "versao": version})
            return doc, True
    except Exception:
        if stored and stored.name:
            stored.storage.delete(stored.name)
        raise


def fiscal_row(item):
    total = Decimal(item.source_values["total"]) if item.source_values.get("total") is not None else item.total
    if total is None or total < 0:
        raise ValueError("O valor do item precisa ser validado.")
    components = None
    if item.pis_importacao is not None and item.cofins_importacao is not None and item.adicional_vedado is not None:
        components = ImportComponents(item.pis_importacao, item.cofins_importacao, item.adicional_vedado)
    row = FiscalRow(str(item.pk), total, origin=item.origin, regime=item.regime,
        eligible_fraction=item.eligible_fraction, previously_credited=item.previously_credited,
        forbidden=item.forbidden, direct_import_proof=item.direct_import_proof,
        import_components=components, evidence=item.evidence)
    return row


def fiscal_result(item):
    return evaluate_row(fiscal_row(item))


def item_blocked(item):
    source_quantity = item.source_values.get("quantity")
    return (source_quantity is not None and item.quantity != Decimal(source_quantity)) or any(
        "total calculado diverge" in w.lower() or "quantidade do inventário diverge" in w.lower()
        for w in item.warnings)


def allocation_complete(item):
    if item_blocked(item) or item.quantity is None or item.quantity <= 0:
        return False
    links = list(item.links.select_related("invoice__document"))
    if not links or any(not l.invoice.document.data.get("protocolo_autorizacao") for l in links):
        return False
    for link in links:
        doc = link.invoice.document
        if FiscalDocument.objects.filter(establishment=doc.establishment, access_key=doc.access_key,
                                         version__gt=doc.version).exists():
            return False
    return sum((l.quantity for l in links), Decimal("0")) == item.quantity


def add_link(item_id, invoice_id, quantity, evidence, user):
    with transaction.atomic():
        item = InventoryItem.objects.select_for_update().select_related("batch__establishment").get(pk=item_id)
        if item.stage != InventoryItem.Stage.DRAFT:
            raise ValueError("O item precisa estar em rascunho.")
        establishment = item.batch.establishment
        Establishment.objects.select_for_update().get(pk=establishment.pk)
        invoice = DocumentItem.objects.select_related("document").get(pk=invoice_id, document__establishment=establishment)
        if item.unit.strip().casefold() != str(invoice.data.get("unit", "")).strip().casefold() or not item.unit.strip():
            raise ValueError("As unidades devem coincidir. Conversões exigem análise documental prévia.")
        if not invoice.document.data.get("protocolo_autorizacao"):
            raise ValueError("A NF-e precisa conter protocolo de autorização.")
        if FiscalDocument.objects.filter(establishment=establishment, access_key=invoice.document.access_key,
                                         version__gt=invoice.document.version).exists():
            raise ValueError("Selecione a versão mais recente do XML.")
        if item_blocked(item):
            raise ValueError("Corrija as divergências ou a precisão da quantidade na origem.")
        if item.quantity is None or item.quantity <= 0 or quantity <= 0 or not evidence.strip():
            raise ValueError("Informe quantidade positiva e evidência documental.")
        # A capacidade de cada item fiscal é controlada por posição/versionamento do estoque.
        previous = list(AllocationLink.objects.filter(stock__batch=item.batch).select_related("invoice__document"))
        stocks = {str(x.pk): x.quantity for x in InventoryItem.objects.filter(batch=item.batch, quantity__isnull=False)}
        if any(l.invoice.document.access_key == invoice.document.access_key and
               l.invoice.document_id != invoice.document_id for l in previous):
            raise ValueError("Remova vínculos da versão anterior deste XML antes de usar a nova versão.")
        invoices = {str(l.invoice_id): l.invoice.quantity for l in previous}
        invoices[str(invoice.pk)] = invoice.quantity
        candidate = Link(str(item.pk), str(invoice.pk), quantity, evidence)
        links = [Link(str(l.stock_id), str(l.invoice_id), l.quantity, l.evidence) for l in previous] + [candidate]
        result = allocate([StockItem(k, v) for k, v in stocks.items() if v >= 0],
                          [InvoiceItem(k, v) for k, v in invoices.items()], links)
        if len(result.allocations) != len(links):
            raise ValueError("Vínculo duplicado ou quantidade superior ao saldo documental.")
        link = AllocationLink.objects.create(stock=item, invoice=invoice, quantity=quantity, evidence=evidence, created_by=user)
        audit(user, establishment.company, "vinculo_criado", link)
        return link


def batch_superseded(batch):
    return InventoryBatch.objects.filter(establishment_id=batch.establishment_id,
        position_date=batch.position_date, version__gt=batch.version).exists()


def reviewed_result(item):
    """Crédito revisado depende da versão atual e das referências documentais."""
    from dataclasses import replace
    row = fiscal_row(item)
    if batch_superseded(item.batch):
        return evaluate_row(replace(row, review_required=True))
    result = evaluate_row(row)
    if result.status in ("elegivel", "parcial") and not allocation_complete(item):
        return evaluate_row(replace(row, review_required=True))
    return result
