from django.db import models
from django.conf import settings
from django.contrib.auth.models import User
from core.models import Status, Currency
from materials.models import Material, Linea
from datetime import date
from sales.models import LinesSaleOrder

class MovementType(models.Model):

    name = models.CharField(verbose_name="Name", max_length=50)
    symbol = models.CharField(verbose_name="Symbol", max_length=10)

    affects_wac = models.BooleanField(default=False, verbose_name="Afecta pmp",
                                      help_text="Marcar si este movimiento debe recalcular el costo promedio.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Movement Type"
        verbose_name_plural="Movement Types"

    def __str__(self):
        return f"{self.symbol} - {self.name}"

class InventoryStatus(models.Model):

    name = models.CharField(max_length=100)
    code= models.CharField(max_length=50, unique=True)

    description = models.TextField(max_length=250, blank=True, verbose_name='Description')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Inventory Status"
        verbose_name_plural="Inventory Statuses"

    def __str__(self):
        return self.name


class InventoryMovements(models.Model):

    id_inventory_movement = models.CharField(verbose_name="Inventory Movement ID", max_length=20, primary_key=True)
    id_material = models.ForeignKey(Material, on_delete=models.PROTECT,verbose_name="Material ID")
    quantity = models.IntegerField(verbose_name="Quantity")

    price = models.FloatField(verbose_name="Price", default= 0.0)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")
    exchange_rate = models.DecimalField(max_digits=18, decimal_places=6, default=1.0, verbose_name="Exchange Rate")

    movement_type = models.ForeignKey(MovementType, on_delete=models.PROTECT,verbose_name="Movement Type")
    inventory_status = models.ForeignKey(InventoryStatus, on_delete=models.PROTECT, verbose_name="Inventory Status")

    sale_order_line = models.ForeignKey(LinesSaleOrder,on_delete=models.PROTECT,null=True,blank=True,related_name="inventory_movements",verbose_name="Sale Order Line")
    purchase_order_line = models.ForeignKey('purchases.LinesPurchaseOrder',on_delete=models.PROTECT,null=True,blank=True,related_name="inventory_movements",verbose_name="Purchase Order Line")
    description = models.TextField(verbose_name="Description", blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Inventory Movement"
        verbose_name_plural="Inventory Movements"

    def __str__(self):
        return f"{self.id_material} - {self.quantity}"

class Stock(models.Model):

    id_material = models.ForeignKey(Material, on_delete=models.CASCADE)
    date = models.DateField(verbose_name='Jorunal Date', default=date.today)
    quantity = models.IntegerField(verbose_name="Quantity", default=0)

    inventory_status = models.ForeignKey(InventoryStatus, on_delete=models.PROTECT, verbose_name="Inventory Status")

    avg_price_usd = models.DecimalField(max_digits=18, decimal_places=6, default= 0.0)
    total_value_usd = models.DecimalField(max_digits=18, decimal_places=4, default=0.0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name="Stock"
        verbose_name_plural="Stocks"
        unique_together = ('date', 'id_material', 'inventory_status')

    def save(self,*args,**kwargs):
        self.total_value_usd = float(self.quantity) * float(self.avg_price_usd)
        super().save(*args,**kwargs)
