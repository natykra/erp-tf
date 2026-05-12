from django.contrib import admin
from .models import SaleStatus, SaleSentStatus, ShippingMethod, TaxCondition

@admin.register(SaleStatus)
class SaleStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol')

@admin.register(SaleSentStatus)
class SaleSentStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol')

@admin.register(ShippingMethod)
class ShippingMethodAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol')

@admin.register(TaxCondition)
class TaxConditionAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol', 'value')