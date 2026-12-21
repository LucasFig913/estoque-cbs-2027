from datetime import date
from decimal import Decimal
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from escritorio.models import (Company, Membership, Establishment, InventoryItem, InventoryBatch,
                              FiscalDocument, DocumentItem)
from escritorio.services import import_inventory, import_document, add_link, reviewed_result
from escritorio.views import batch_blocked


class EscritorioTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = TemporaryDirectory()
        cls.override = override_settings(MEDIA_ROOT=cls.media.name)
        cls.override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.override.disable()
        cls.media.cleanup()

    def setUp(self):
        user = get_user_model()
        self.operator = user.objects.create_user("operador")
        self.reviewer = user.objects.create_user("revisor")
        self.other = user.objects.create_user("outro")
        self.company = Company.objects.create(name="Empresa temporária de teste")
        self.est = Establishment.objects.create(company=self.company, name="Teste temporário", cnpj="12345678000190")
        Membership.objects.create(company=self.company, user=self.operator, role="operador")
        Membership.objects.create(company=self.company, user=self.reviewer, role="revisor")
        self.ids = [self.company.pk, self.est.pk]

    def inventory(self, position=date(2026, 12, 31), cost="100"):
        data = f"Codigo;Descricao;Unidade;Quantidade;Custo unitario;Grupo\nP1;Produto;UN;2;{cost};Grupo\n".encode()
        return import_inventory(self.est, self.operator, SimpleUploadedFile("estoque.csv", data), position)

    def xml(self, description="Produto"):
        key = "1" * 44
        text = f"""<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">
        <NFe><infNFe Id="NFe{key}"><dest><CNPJ>{self.est.cnpj}</CNPJ></dest>
        <det nItem="1"><prod><cProd>P1</cProd><xProd>{description}</xProd><qCom>2</qCom><uCom>UN</uCom><vProd>200</vProd></prod></det>
        </infNFe></NFe><protNFe><infProt><chNFe>{key}</chNFe><cStat>100</cStat></infProt></protNFe></nfeProc>"""
        return import_document(self.est, self.operator, SimpleUploadedFile("nota.xml", text.encode()))

    def url(self, name, *args):
        return reverse(name, args=[*self.ids, *args])

    def test_import_idempotencia_versao_e_acesso(self):
        batch, created = self.inventory()
        self.assertTrue(created)
        same, created = self.inventory()
        self.assertFalse(created)
        self.assertEqual(batch.pk, same.pk)
        new, created = self.inventory(cost="101")
        self.assertTrue(created)
        self.assertEqual(new.version, 2)
        self.assertEqual(batch.items.count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("lote", batch.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url("original", "estoque", batch.pk)).status_code, 404)
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(self.url("original", "estoque", batch.pk)).status_code, 200)

    def test_rotas_e_revisao_independente(self):
        batch, _ = self.inventory()
        doc, _ = self.xml()
        item = batch.items.get()
        invoice = doc.items.get()
        self.client.force_login(self.operator)
        for url in [reverse("inicio"), reverse("empresa", args=[self.company.pk]),
                    self.url("estabelecimento"), self.url("lote", batch.pk),
                    self.url("item", batch.pk, item.pk), self.url("exportar", batch.pk),
                    self.url("f150", batch.pk), self.url("importar_estoque"), self.url("importar_xml")]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        item_url = self.url("item", batch.pk, item.pk)
        response = self.client.post(item_url, {"acao": "vinculo", "invoice": invoice.pk,
                                              "quantity": "2", "evidence": "Referência verificada"})
        self.assertEqual(response.status_code, 302)
        response = self.client.post(item_url, {"acao": "proposta", "origin": "nacional", "regime": "cumulativo",
            "previously_credited": "false", "forbidden": "false", "evidence": "Documentos conferidos"})
        self.assertEqual(response.status_code, 302)
        self.client.post(item_url, {"acao": "enviar"})
        item.refresh_from_db()
        self.assertEqual(item.stage, "enviado")
        self.assertEqual(self.client.post(item_url, {"acao": "revisao", "decision": "aprovar", "note": "Revisão",
                                                     "verified": "on"}).status_code, 403)
        self.client.force_login(self.reviewer)
        self.client.post(item_url, {"acao": "revisao", "decision": "aprovar", "note": "Conferência independente",
                                    "verified": "on"})
        item.refresh_from_db()
        self.assertEqual(item.stage, "aprovado")
        self.assertEqual(reviewed_result(item).credit, Decimal("18.50"))
        self.assertEqual(self.client.get(self.url("f150", batch.pk), {"grupo": "Grupo"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("auditoria", args=[self.company.pk])).status_code, 200)
        newer, _ = self.inventory(cost="101")
        self.assertTrue(batch_blocked(batch))
        self.assertFalse(batch_blocked(newer))
        self.assertEqual(reviewed_result(item).status, "pendente")
        self.assertEqual(reviewed_result(item).credit, 0)
        self.assertEqual(self.client.get(self.url("original", "estoque", batch.pk)).status_code, 200)
        projection = self.client.get(self.url("f150", batch.pk), {"grupo": "Grupo"})
        self.assertIsNone(projection.context["projection"])
        self.xml("Revisão do documento")
        self.assertEqual(reviewed_result(item).status, "pendente")
        export = self.client.get(self.url("exportar", batch.pk)).content.decode()
        self.assertNotIn("18.50", export)
        self.assertEqual(self.client.get(self.url("f150", batch.pk), {"grupo": "Grupo"}).status_code, 200)

    def test_posicao_anterior_e_comparacao(self):
        previous, _ = self.inventory(date(2026, 11, 30))
        current, _ = self.inventory()
        self.assertTrue(batch_blocked(previous))
        self.assertFalse(batch_blocked(current))
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(self.url("comparar", current.pk, previous.pk)).status_code, 200)

    def test_unidade_incompativel_e_limite(self):
        batch, _ = self.inventory()
        doc, _ = self.xml()
        item = batch.items.get()
        with self.assertRaises(ValueError):
            add_link(item.pk, doc.items.get().pk, Decimal("3"), "Evidência", self.operator)
        item.unit = "CX"
        item.save()
        with self.assertRaises(ValueError):
            add_link(item.pk, doc.items.get().pk, Decimal("1"), "Evidência", self.operator)

    def test_sem_evidencia_nao_ha_credito(self):
        batch, _ = self.inventory()
        item = batch.items.get()
        self.assertEqual(reviewed_result(item).status, "pendente")
        self.assertEqual(reviewed_result(item).credit, 0)
