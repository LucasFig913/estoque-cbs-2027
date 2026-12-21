import csv
from datetime import date
from collections import Counter
from decimal import Decimal
from pathlib import Path
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from .forms import (CompanyForm, EstablishmentForm, MemberForm, InventoryForm, DocumentForm,
                    ProposalForm, LinkForm, ReviewForm)
from .models import (Company, Membership, Establishment, InventoryBatch, InventoryItem, FiscalDocument,
                     DocumentItem, AllocationLink, AuditEvent)
from .services import (audit, import_inventory, import_document, fiscal_result, allocation_complete, add_link, reviewed_result, item_blocked, batch_superseded)


def company_access(user, company_id, roles=None):
    member = Membership.objects.filter(user=user, company_id=company_id).select_related("company").first()
    if not member:
        raise Http404()
    if roles and member.role not in roles:
        raise PermissionDenied()
    return member


def establishment_access(user, company_id, establishment_id, roles=None):
    member = company_access(user, company_id, roles)
    establishment = get_object_or_404(Establishment, pk=establishment_id, company_id=company_id)
    return member, establishment


def batch_access(user, company_id, establishment_id, batch_id, roles=None):
    member, establishment = establishment_access(user, company_id, establishment_id, roles)
    batch = get_object_or_404(InventoryBatch, pk=batch_id, establishment=establishment)
    return member, establishment, batch


def item_access(user, company_id, establishment_id, batch_id, item_id, roles=None):
    member, establishment, batch = batch_access(user, company_id, establishment_id, batch_id, roles)
    item = get_object_or_404(InventoryItem, pk=item_id, batch=batch)
    return member, establishment, batch, item


@login_required
def inicio(request):
    memberships = Membership.objects.filter(user=request.user).select_related("company").order_by("company__name")
    return render(request, "escritorio/inicio.html", {"memberships": memberships})


@login_required
@require_http_methods(["GET", "POST"])
def company_create(request):
    if not request.user.is_superuser:
        raise PermissionDenied()
    form = CompanyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            company = Company.objects.create(**form.cleaned_data)
            Membership.objects.create(company=company, user=request.user, role=Membership.Role.ADMIN)
            audit(request.user, company, "empresa_criada", company)
        return redirect("empresa", company_id=company.pk)
    return render(request, "escritorio/form.html", {"form": form, "title": "Nova empresa"})


@login_required
def company_view(request, company_id):
    member = company_access(request.user, company_id)
    return render(request, "escritorio/empresa.html", {"member": member,
        "establishments": member.company.establishments.all(),
        "members": member.company.memberships.select_related("user") if member.role == "admin" else []})


@login_required
@require_http_methods(["GET", "POST"])
def establishment_create(request, company_id):
    member = company_access(request.user, company_id, ["admin"])
    form = EstablishmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if Establishment.objects.filter(company_id=company_id, cnpj=form.cleaned_data["cnpj"]).exists():
            form.add_error("cnpj", "CNPJ já cadastrado nesta empresa.")
        else:
            with transaction.atomic():
                obj = Establishment.objects.create(company=member.company, **form.cleaned_data)
                audit(request.user, member.company, "estabelecimento_criado", obj)
            return redirect("empresa", company_id=company_id)
    return render(request, "escritorio/form.html", {"form": form, "title": "Novo estabelecimento"})


@login_required
@require_http_methods(["GET", "POST"])
def member_create(request, company_id):
    member = company_access(request.user, company_id, ["admin"])
    form = MemberForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = get_user_model().objects.filter(username=form.cleaned_data["username"]).first()
        if not user:
            form.add_error("username", "Usuário não encontrado. Cadastre a conta pelo comando de gestão.")
        elif Membership.objects.filter(company_id=company_id, user=user).exists():
            form.add_error("username", "Usuário já pertence à empresa.")
        else:
            with transaction.atomic():
                obj = Membership.objects.create(company=member.company, user=user, role=form.cleaned_data["role"])
                audit(request.user, member.company, "membro_adicionado", obj, {"perfil": obj.role})
            return redirect("empresa", company_id=company_id)
    return render(request, "escritorio/form.html", {"form": form, "title": "Adicionar membro"})


@login_required
def establishment_view(request, company_id, establishment_id):
    member, establishment = establishment_access(request.user, company_id, establishment_id)
    return render(request, "escritorio/estabelecimento.html", {"member": member, "establishment": establishment,
        "batches": establishment.batches.all(), "documents": establishment.documents.order_by("access_key", "-version")})


@login_required
@require_http_methods(["GET", "POST"])
def inventory_upload(request, company_id, establishment_id):
    member, establishment = establishment_access(request.user, company_id, establishment_id, ["admin", "operador"])
    form = InventoryForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            batch, created = import_inventory(establishment, request.user, form.cleaned_data["file"],
                form.cleaned_data["position_date"], sheet=form.cleaned_data["sheet"] or None)
        except ValueError as exc:
            form.add_error("file", str(exc))
        else:
            messages.success(request, "Estoque importado." if created else "Arquivo já importado nesta posição.")
            return redirect("lote", company_id=company_id, establishment_id=establishment_id, batch_id=batch.pk)
    return render(request, "escritorio/form.html", {"form": form, "title": "Importar estoque"})


@login_required
@require_http_methods(["GET", "POST"])
def document_upload(request, company_id, establishment_id):
    member, establishment = establishment_access(request.user, company_id, establishment_id, ["admin", "operador"])
    form = DocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            doc, created = import_document(establishment, request.user, form.cleaned_data["file"])
        except ValueError as exc:
            form.add_error("file", str(exc))
        else:
            messages.success(request, "XML importado." if created else "XML já importado.")
            return redirect("estabelecimento", company_id=company_id, establishment_id=establishment_id)
    return render(request, "escritorio/form.html", {"form": form, "title": "Importar NF-e"})


@login_required
def batch_view(request, company_id, establishment_id, batch_id):
    member, establishment, batch = batch_access(request.user, company_id, establishment_id, batch_id)
    items = batch.items.all()
    stage = request.GET.get("etapa", "")
    counts = Counter(items.values_list("stage", flat=True))
    if stage in InventoryItem.Stage.values:
        items = items.filter(stage=stage)
    page = Paginator(items, 100).get_page(request.GET.get("pagina"))
    pending_groups = list(batch.items.exclude(stage=InventoryItem.Stage.APPROVED).values("group", "stage"))
    groups = Counter((x["group"] or "Sem grupo", x["stage"]) for x in pending_groups)
    totals = {"credit": Decimal(0), "eligible": Decimal(0), "excluded": Decimal(0)}
    for item in batch.items.filter(stage=InventoryItem.Stage.APPROVED):
        result = reviewed_result(item)
        totals["credit"] += result.credit
        totals["eligible"] += result.eligible_base
        totals["excluded"] += result.excluded_base
    others = establishment.batches.exclude(pk=batch.pk)
    return render(request, "escritorio/lote.html", {"member": member, "establishment": establishment,
        "others": others, "blocked": batch_blocked(batch),
        "batch": batch, "page": page, "counts": counts, "groups": sorted(groups.items()), "totals": totals})


def proposal_initial(item):
    data = {k: getattr(item, k) for k in ("origin", "regime", "eligible_fraction", "direct_import_proof",
        "pis_importacao", "cofins_importacao", "adicional_vedado", "evidence")}
    for k in ("previously_credited", "forbidden"):
        v = getattr(item, k)
        data[k] = "" if v is None else str(v).lower()
    return data


@login_required
@require_http_methods(["GET", "POST"])
def item_view(request, company_id, establishment_id, batch_id, item_id):
    member, establishment, batch, item = item_access(request.user, company_id, establishment_id, batch_id, item_id)
    can_edit = member.role in ["admin", "operador"] and item.stage == InventoryItem.Stage.DRAFT
    can_review = member.role in ["admin", "revisor"] and item.stage == InventoryItem.Stage.SUBMITTED and item.proposed_by_id != request.user.pk
    form = ProposalForm(initial=proposal_initial(item))
    review = ReviewForm()
    link_form = LinkForm()
    invoices = DocumentItem.objects.filter(document__establishment=establishment).select_related("document")
    link_form.fields["invoice"].queryset = invoices
    if request.method == "POST":
        action = request.POST.get("acao")
        if action == "proposta":
            if not can_edit:
                raise PermissionDenied()
            form = ProposalForm(request.POST)
            if form.is_valid():
                with transaction.atomic():
                    current = InventoryItem.objects.select_for_update().get(pk=item.pk)
                    if current.stage != InventoryItem.Stage.DRAFT:
                        raise PermissionDenied()
                    for k, value in form.cleaned_data.items():
                        setattr(current, k, value)
                    current.proposed_by = request.user
                    current.save()
                    audit(request.user, establishment.company, "proposta_salva", current,
                          {k: str(v) if v is not None else None for k, v in form.cleaned_data.items()})
                return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        elif action == "vinculo":
            if not can_edit:
                raise PermissionDenied()
            link_form = LinkForm(request.POST)
            link_form.fields["invoice"].queryset = invoices
            if link_form.is_valid():
                try:
                    add_link(item.pk, link_form.cleaned_data["invoice"].pk, link_form.cleaned_data["quantity"],
                             link_form.cleaned_data["evidence"], request.user)
                except ValueError as exc:
                    link_form.add_error(None, str(exc))
                else:
                    return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        elif action == "reabrir":
            if member.role not in ["admin", "revisor"] or item.stage != InventoryItem.Stage.APPROVED or batch_superseded(batch):
                raise PermissionDenied()
            if reviewed_result(item).status != "pendente":
                raise PermissionDenied()
            with transaction.atomic():
                current = InventoryItem.objects.select_for_update().get(pk=item.pk)
                if current.stage != InventoryItem.Stage.APPROVED:
                    raise PermissionDenied()
                audit(request.user, establishment.company, "revisao_reaberta", current,
                    {"revisor_anterior": current.reviewed_by_id, "fundamento_anterior": current.review_note})
                current.stage = InventoryItem.Stage.DRAFT
                current.reviewed_by = None
                current.review_note = ""
                current.proposed_by = None
                current.save(update_fields=["stage", "reviewed_by", "review_note", "proposed_by"])
            return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        elif action == "remover_vinculo":
            if not can_edit:
                raise PermissionDenied()
            with transaction.atomic():
                current = InventoryItem.objects.select_for_update().get(pk=item.pk)
                if current.stage != InventoryItem.Stage.DRAFT:
                    raise PermissionDenied()
                link = get_object_or_404(AllocationLink, pk=request.POST.get("vinculo_id"), stock=current)
                audit(request.user, establishment.company, "vinculo_removido", link,
                      {"item": current.pk, "nf": link.invoice_id, "quantidade": str(link.quantity)})
                link.delete()
            return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        elif action == "enviar":
            if not can_edit:
                raise PermissionDenied()
            with transaction.atomic():
                current = InventoryItem.objects.select_for_update().get(pk=item.pk)
                if current.stage != InventoryItem.Stage.DRAFT or not current.proposed_by_id:
                    messages.error(request, "Salve uma proposta antes de enviar.")
                else:
                    try:
                        if item_blocked(current):
                            raise ValueError("Corrija a divergência do item na origem.")
                        if batch_blocked(batch):
                            raise ValueError("A aprovação exige a versão atual de 31/12/2026 e controles sem divergências.")
                        result = fiscal_result(current)
                        if result.status == "pendente":
                            raise ValueError(result.reason)
                        if result.status in ("elegivel", "parcial") and not allocation_complete(current):
                            raise ValueError("Vincule integralmente a quantidade a NF-e autorizadas antes do envio.")
                    except ValueError as exc:
                        messages.error(request, str(exc))
                    else:
                        current.stage = InventoryItem.Stage.SUBMITTED
                        current.save(update_fields=["stage"])
                        audit(request.user, establishment.company, "item_enviado", current)
            return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        elif action == "revisao":
            if not can_review:
                raise PermissionDenied()
            review = ReviewForm(request.POST)
            if review.is_valid():
                with transaction.atomic():
                    current = InventoryItem.objects.select_for_update().get(pk=item.pk)
                    if current.stage != InventoryItem.Stage.SUBMITTED or current.proposed_by_id == request.user.pk:
                        raise PermissionDenied()
                    if review.cleaned_data["decision"] == "aprovar":
                        if not review.cleaned_data["verified"]:
                            review.add_error("verified", "Confirme a verificação documental independente.")
                            return render(request, "escritorio/item.html", {"member": member, "establishment": establishment,
                                "batch": batch, "item": item, "can_edit": can_edit, "can_review": can_review,
                                "form": form, "review": review, "link_form": link_form,
                                "links": item.links.select_related("invoice__document"), "result": fiscal_result(item)})
                        if batch_blocked(batch) or item_blocked(current):
                            raise PermissionDenied()
                        result = fiscal_result(current)
                        if result.status == "pendente" or (result.status in ("elegivel", "parcial") and not allocation_complete(current)):
                            raise PermissionDenied()
                        current.stage = InventoryItem.Stage.APPROVED
                        current.reviewed_by = request.user
                    else:
                        current.stage = InventoryItem.Stage.DRAFT
                        current.reviewed_by = None
                    current.review_note = review.cleaned_data["note"]
                    current.save(update_fields=["stage", "reviewed_by", "review_note"])
                    audit(request.user, establishment.company, "revisao_" + review.cleaned_data["decision"], current,
                          {"fundamento": current.review_note, "verificacao_independente": review.cleaned_data["verified"]})
                return redirect("item", company_id=company_id, establishment_id=establishment_id, batch_id=batch_id, item_id=item_id)
        else:
            raise Http404()
    try:
        result = reviewed_result(item) if batch_superseded(batch) else fiscal_result(item)
    except ValueError:
        result = None
    return render(request, "escritorio/item.html", {"member": member, "establishment": establishment, "batch": batch,
        "item": item, "can_edit": can_edit, "can_review": can_review, "form": form, "review": review,
        "link_form": link_form, "links": item.links.select_related("invoice__document"), "result": result,
        "can_reopen": member.role in ["admin", "revisor"] and item.stage == InventoryItem.Stage.APPROVED
            and not batch_superseded(batch) and reviewed_result(item).status == "pendente"})


@login_required
def original_download(request, company_id, establishment_id, kind, object_id):
    _, establishment = establishment_access(request.user, company_id, establishment_id)
    if kind == "estoque":
        obj = get_object_or_404(InventoryBatch, pk=object_id, establishment=establishment)
    elif kind == "xml":
        obj = get_object_or_404(FiscalDocument, pk=object_id, establishment=establishment)
    else:
        raise Http404()
    response = FileResponse(obj.original.open("rb"), as_attachment=True, filename=Path(obj.filename).name,
                            content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


def safe_csv(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


@login_required
def batch_export(request, company_id, establishment_id, batch_id):
    _, establishment, batch = batch_access(request.user, company_id, establishment_id, batch_id)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="estoque-{batch.pk}.csv"'
    response["Cache-Control"] = "private, no-store"
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Linha", "Aba", "Código", "Descrição", "Variação", "Unidade", "Quantidade", "Custo unitário",
        "Total", "Grupo", "Etapa", "Origem", "Regime", "Base elegível revisada", "Base excluída revisada",
        "Base pendente", "Crédito revisado", "Motivo", "Evidência", "Revisor"])
    for item in batch.items.select_related("reviewed_by"):
        result = None
        if item.stage == InventoryItem.Stage.APPROVED:
            result = reviewed_result(item)
        values = [item.source_row, item.sheet, item.code, item.description, item.variation, item.unit, item.quantity,
            item.source_values.get("unit_cost", item.unit_cost), item.source_values.get("total", item.total), item.group, item.stage, item.origin, item.regime,
            result.eligible_base if result else "", result.excluded_base if result else "",
            result.pending_base if result else item.total, result.credit if result else "",
            result.reason if result else "Aguardando revisão", item.evidence,
            item.reviewed_by.username if item.reviewed_by else ""]
        writer.writerow([safe_csv(v) for v in values])
    return response


@login_required
def batch_compare(request, company_id, establishment_id, batch_id, other_id):
    _, establishment, batch = batch_access(request.user, company_id, establishment_id, batch_id)
    other = get_object_or_404(InventoryBatch, pk=other_id, establishment=establishment)
    if batch.pk == other.pk:
        raise Http404()
    def group_rows(lot):
        groups = {}
        unlinked = 0
        for item in lot.items.all():
            if not item.code:
                unlinked += 1
                continue
            key = (item.code, item.variation, item.unit)
            entry = groups.setdefault(key, [Decimal(0), Decimal(0), True])
            if item.quantity is None or item.total is None:
                entry[2] = False
            else:
                entry[0] += item.quantity
                entry[1] += item.total
        return groups, unlinked
    current, current_missing = group_rows(batch)
    previous, previous_missing = group_rows(other)
    rows = []
    for key in sorted(current.keys() | previous.keys()):
        new = current.get(key, [Decimal(0), Decimal(0), True])
        old = previous.get(key, [Decimal(0), Decimal(0), True])
        if new[:2] != old[:2] or not new[2] or not old[2]:
            rows.append((key, new, old, new[1] - old[1] if new[2] and old[2] else None))
    return render(request, "escritorio/comparar.html", {"batch": batch, "other": other,
        "establishment": establishment, "rows": Paginator(rows, 100).get_page(request.GET.get("pagina")),
        "missing": (current_missing, previous_missing)})


@login_required
def f150_view(request, company_id, establishment_id, batch_id):
    from cbs_core.fiscal import project_domestic_f150
    from .services import fiscal_row
    _, establishment, batch = batch_access(request.user, company_id, establishment_id, batch_id)
    group = request.GET.get("grupo", "")
    groups = batch.items.exclude(group="").values_list("group", flat=True).distinct().order_by("group")
    projection = None
    if group:
        items = list(batch.items.filter(group=group))
        if not items or any(i.stage != InventoryItem.Stage.APPROVED for i in items) or batch_blocked(batch):
            messages.error(request, "O grupo precisa de revisão integral e posição válida.")
        elif any(reviewed_result(i).status == "pendente" for i in items):
            messages.error(request, "Há referências documentais desatualizadas no grupo.")
        else:
            projection = project_domestic_f150([fiscal_row(i) for i in items], group)
    return render(request, "escritorio/f150.html", {"batch": batch, "establishment": establishment,
        "groups": groups, "group": group, "projection": projection})


def batch_blocked(batch):
    return batch_superseded(batch) or batch.position_date != date(2026, 12, 31) or any("diverge da posição" in warning or "diverge da posição informada" in warning
               or "total de controle" in warning or "ficaram fora da soma" in warning
               for warning in batch.warnings)


@login_required
def audit_view(request, company_id):
    member = company_access(request.user, company_id, ["admin", "revisor"])
    events = AuditEvent.objects.filter(company=member.company).select_related("actor")
    return render(request, "escritorio/auditoria.html", {"member": member,
        "page": Paginator(events, 100).get_page(request.GET.get("pagina"))})
