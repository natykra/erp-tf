from django.contrib import admin
from .models import MovementType, InventoryStatus, InventoryMovements, Stock
from .views import sync_daily_stock_background

@admin.register(MovementType)
class MovementTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'symbol', 'affects_wac')

@admin.register(InventoryStatus)
class InventoryStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'code')

def has_add_permission(self, request):
    return False

def has_change_permission(self, request, obj=None):
    return False

def has_delete_permission(self, request, obj=None):
    return False

@admin.action(description='Recalcular Stock y PMP Histórico (USD)')
def recalculate_stock(modeladmin, request, queryset):
    try:
        sync_daily_stock_background()
        modeladmin.message_user(request, "Sincronización completada: El stock y PMP se han recalculado en USD.")
    except Exception as e:
        modeladmin.message_user(request, f"Error en la sincronización: {e}", level='error')

@admin.register(InventoryMovements)
class InventoryMovementAdmin(admin.ModelAdmin):
    list_display = ('id_inventory_movement','currency','id_material', 'quantity', 'movement_type', 'created_at')

@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ('date', 'id_material', 'quantity', 'avg_price_usd', 'total_value_usd')
    actions = [recalculate_stock]