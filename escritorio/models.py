import uuid
from pathlib import Path
from django.conf import settings
from django.db import models


def private_path(instance, filename):
    return f"originais/{instance.establishment_id}/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class Company(models.Model):
    name = models.CharField("Razão social", max_length=200)

    def __str__(self):
        return self.name


class Membership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrador"
        OPERATOR = "operador", "Operador"
        REVIEWER = "revisor", "Revisor"

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="company_memberships")
    role = models.CharField(max_length=12, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "user"], name="membership_unique")]


class Establishment(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="establishments")
    name = models.CharField("Nome", max_length=200)
    cnpj = models.CharField("CNPJ", max_length=14)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "cnpj"], name="establishment_unique")]

    def __str__(self):
        return f"{self.name} · {self.cnpj}"


class InventoryBatch(models.Model):
    establishment = models.ForeignKey(Establishment, on_delete=models.PROTECT, related_name="batches")
    position_date = models.DateField("Data da posição")
    version = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    original = models.FileField(upload_to=private_path)
    filename = models.CharField(max_length=255)
    warnings = models.JSONField(default=list)
    total = models.DecimalField(max_digits=28, decimal_places=8)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-position_date", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["establishment", "position_date", "version"], name="batch_version_unique"),
            models.UniqueConstraint(fields=["establishment", "position_date", "sha256"], name="batch_hash_unique"),
        ]


class InventoryItem(models.Model):
    class Stage(models.TextChoices):
        DRAFT = "rascunho", "Rascunho"
        SUBMITTED = "enviado", "Aguardando revisão"
        APPROVED = "aprovado", "Revisado"

    batch = models.ForeignKey(InventoryBatch, on_delete=models.PROTECT, related_name="items")
    source_row = models.PositiveIntegerField()
    sheet = models.CharField(max_length=200, blank=True)
    code = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    variation = models.CharField(max_length=200, blank=True)
    unit = models.CharField(max_length=40, blank=True)
    quantity = models.DecimalField(max_digits=28, decimal_places=8, null=True)
    unit_cost = models.DecimalField(max_digits=28, decimal_places=8, null=True)
    total = models.DecimalField(max_digits=28, decimal_places=8, null=True)
    invoice_key = models.CharField(max_length=100, blank=True)
    group = models.CharField(max_length=200, blank=True)
    warnings = models.JSONField(default=list)
    source_values = models.JSONField(default=dict)
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.DRAFT)
    origin = models.CharField(max_length=30, default="desconhecida")
    regime = models.CharField(max_length=30, default="desconhecido")
    eligible_fraction = models.DecimalField(max_digits=12, decimal_places=8, null=True, blank=True)
    previously_credited = models.BooleanField(null=True, default=None)
    forbidden = models.BooleanField(null=True, default=None)
    direct_import_proof = models.BooleanField(default=False)
    pis_importacao = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    cofins_importacao = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    adicional_vedado = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    evidence = models.TextField(blank=True)
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ["sheet", "source_row", "id"]


class FiscalDocument(models.Model):
    establishment = models.ForeignKey(Establishment, on_delete=models.PROTECT, related_name="documents")
    access_key = models.CharField(max_length=44)
    version = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    original = models.FileField(upload_to=private_path)
    filename = models.CharField(max_length=255)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    data = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["establishment", "access_key", "version"], name="document_version_unique"),
            models.UniqueConstraint(fields=["establishment", "sha256"], name="document_hash_unique"),
        ]


class DocumentItem(models.Model):
    document = models.ForeignKey(FiscalDocument, on_delete=models.PROTECT, related_name="items")
    number = models.CharField(max_length=20)
    code = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=28, decimal_places=8)
    data = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["document", "number"], name="document_item_unique")]


class AllocationLink(models.Model):
    stock = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="links")
    invoice = models.ForeignKey(DocumentItem, on_delete=models.PROTECT, related_name="links")
    quantity = models.DecimalField(max_digits=28, decimal_places=8)
    evidence = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["stock", "invoice"], name="allocation_pair_unique")]


class AuditEvent(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=80)
    object_ref = models.CharField(max_length=100)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
