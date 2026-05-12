from django.contrib import admin
from .models import OrderStatus, GoodReceiptStatus

@admin.register(OrderStatus)
class OrderStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol')

@admin.register(GoodReceiptStatus)
class GoodReceiptStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol')

