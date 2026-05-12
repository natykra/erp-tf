from django.urls import path
from . import views

app_name = 'customers'

urlpatterns = [
    path('', views.customers_list, name='customers_list'),
    path('create/', views.customer_create, name='customer_create'),
    path('<str:pk>/edit/', views.customer_edit, name='customer_edit'),
    path('<str:pk>/delete/', views.customer_delete, name='customer_delete'),
    path('bulk-create/', views.customer_bulk_create, name='customer_bulk_create'),
    path('bulk/template/', views.download_template_customers, name='download_template_customers'),
    path('<str:customer_id>/detail/', views.customer_account_detail, name='customer_account_detail'),
    path('customers/<str:customer_pk>/account/pdf/', views.export_customer_account_pdf, name='customer_account_pdf'),
]