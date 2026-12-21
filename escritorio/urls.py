from django.urls import path
from . import views
urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("empresas/nova/", views.company_create, name="nova_empresa"),
    path("empresas/<int:company_id>/", views.company_view, name="empresa"),
    path("empresas/<int:company_id>/estabelecimentos/novo/", views.establishment_create, name="novo_estabelecimento"),
    path("empresas/<int:company_id>/membros/novo/", views.member_create, name="novo_membro"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/", views.establishment_view, name="estabelecimento"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/estoque/importar/", views.inventory_upload, name="importar_estoque"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/xml/importar/", views.document_upload, name="importar_xml"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/originais/<str:kind>/<int:object_id>/", views.original_download, name="original"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/lotes/<int:batch_id>/", views.batch_view, name="lote"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/lotes/<int:batch_id>/exportar/", views.batch_export, name="exportar"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/lotes/<int:batch_id>/itens/<int:item_id>/", views.item_view, name="item"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/lotes/<int:batch_id>/comparar/<int:other_id>/", views.batch_compare, name="comparar"),
    path("empresas/<int:company_id>/estabelecimentos/<int:establishment_id>/lotes/<int:batch_id>/f150/", views.f150_view, name="f150"),
    path("empresas/<int:company_id>/auditoria/", views.audit_view, name="auditoria"),
]
