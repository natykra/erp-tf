from django.urls import path
from . import views

app_name = 'suppliers'

urlpatterns = [
    path('', views.suppliers_list, name='suppliers_list'),
    path('create/', views.supplier_create, name='supplier_create'),
    path('<str:pk>/edit/', views.supplier_edit, name='supplier_edit'),
    path('<str:pk>/delete/', views.supplier_delete, name='supplier_delete'),
    path('bulk-create/', views.supplier_bulk_create, name='supplier_bulk_create'),
    path('bulk/template/', views.download_template_suppliers, name='download_template_suppliers'),
    path('<str:supplier_id>/detail/', views.supplier_account_detail, name='supplier_account_detail'),
]