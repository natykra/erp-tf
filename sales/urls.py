from django.urls import path
from . import views

app_name = 'sales'

urlpatterns = [
    path('',views.sale_order_list, name='sale_order_list'),
    path('status-report/', views.sale_status_report, name='sale_status_report'),

    path('create/', views.sale_order_form, name='sale_order_form'),
    path('<int:pk>/detail/', views.sale_order_detail, name='sale_order_detail'),
    path('<int:pk>/edit/', views.sale_order_edit, name='sale_order_edit'),

    path('api/save/', views.save_sale_order, name='save_sale_order'),
    path('sale_order/<int:order_id>/pdf/', views.export_sale_order_pdf, name='export_sale_order_pdf'),

    path('sent-delivery/post/', views.post_sales_delivery, name='post_sales_delivery'),
    path('<str:so_pk>/sent-delivery/create/', views.sale_delivery_form, name='sale_delivery_create'),

    path('<str:so_pk>/invoice/create/', views.sale_inovice_form, name='sale_invoice_create'),
    path('api/post_invoice/', views.post_sale_invoice, name='post_sale_invoice'),

    path('api/customer/details/<str:customer_id>/', views.get_customer_details, name='get_customer_detials'),
    path('api/materials-by-linea/', views.get_materials_by_linea, name='get_materials_by_linea'),
    path('api/materials/details/<str:material_id>/', views.get_material_details, name='get_material_details'),
    path('api/materials/material-cost/<str:material_id>/', views.get_material_cost, name='get_material_cost'),
]