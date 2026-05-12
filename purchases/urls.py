from django.urls import path
from . import views

app_name = 'purchases'

urlpatterns = [
    path('',views.purchase_order_list, name='purchase_order_list'),
    path('create/', views.purchase_order_form, name='purchase_order_form'),
    path('<str:po_pk>/detail/', views.purchase_order_detail, name='purchase_order_detail'),
    path('<str:po_pk>/edit/', views.purchase_order_edit, name='purchase_order_edit'),
    
    path('goods-receipt/post/', views.post_goods_receipt, name='post_goods_receipt'),
    path('<str:po_pk>/goods-receipt/create/', views.good_receipt_form, name='goods_receipt_create'),
    
    path('<str:po_pk>/force-close/', views.force_close_purchase_order, name="force_close"),

    path('api/save_order/', views.save_purchase_order, name='save_purchase_order'),
    
    path('<str:po_pk>/invoice/create/', views.purchase_invoice_form, name='purchase_invoice_create'),
    path('api/post_invoice/', views.post_purchase_invoice, name='post_purchase_invoice'),
    
    path('api/supplier/details/<str:supplier_id>/', views.get_supplier_details, name='api_supplier_details'),
    path('api/material/details/<str:material_id>/', views.get_material_details, name='api_material_details'),
    path('api/materials-by-linea/', views.get_materials_by_linea, name='materials_by_linea'),
]