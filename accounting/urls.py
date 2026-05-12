from django.urls import path
from . import views

app_name = 'accounting'

urlpatterns = [
    path('payment/add/',views.payment_create_view, name='payment_add'),
    path('save_payment/', views.save_payment, name='save_payment'),
    path('api/balance/<str:entity_type>/<str:entity_id>/',views.get_customer_supplier_balance, name='get_balance'),
]