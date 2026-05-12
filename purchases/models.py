from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from suppliers.models import Supplier
from materials.models import Material, Linea
from core.models import Currency
from decimal import Decimal

class OrderStatus(models.Model):

    name = models.CharField(max_length=200, verbose_name="Name")
    symbol = models.CharField(max_length=100, blank=True, verbose_name="Symbol")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Order Status"
        verbose_name_plural="Order Status"

    def __str__(self):
        return self.symbol
    
class PurchaseOrder(models.Model):

    id_purchase_order = models.CharField(max_length=10, primary_key=True, verbose_name="ID Purchase Order")
    id_supplier = models.ForeignKey(Supplier, default=1, on_delete=models.PROTECT, verbose_name="Supplier")
    issue_date = models.DateField(auto_now_add=True)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=4, default=1.0000, verbose_name="FX")
    status = models.ForeignKey(OrderStatus, default=1, on_delete=models.PROTECT, verbose_name="Status")

    delivery_date = models.DateField(verbose_name='Delivery Date')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Purchase Order"
        verbose_name_plural="Purchase Orders"
    def __str__(self):
        return self.id_purchase_order
    
class LinesPurchaseOrder(models.Model):

    id_purchase_order_line = models.CharField(max_length=10, verbose_name="ID Purchase Order Line")
    id_purchase_order = models.ForeignKey(PurchaseOrder, default=1, on_delete=models.PROTECT, verbose_name="Purchase Order")
    id_material = models.ForeignKey(Material, default=1, on_delete=models.PROTECT, verbose_name="Material", related_name="material_purchase_lines")
    position = models.IntegerField(default=1, verbose_name="Position")
    quantity = models.IntegerField(default=0, verbose_name="Quantity", validators=[MinValueValidator(1)])
    received_quantity = models.IntegerField(default=0, verbose_name="Received Quantity")

    price = models.DecimalField(max_digits=19, decimal_places=4, verbose_name="Unit Price (calculated)")
    currency_supplier = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")

    inventory_movement_ref = models.CharField(max_length=10, blank=True, null=True, verbose_name="Inventory Movement ID")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Purchase Order"
        verbose_name_plural="Lines Purchase Orders"

    @property
    def unitprice(self):
        return self.price.quantize(Decimal('0.01'))
    
    @property
    def totalprice(self):
        total = self.price * self.quantity 
        return total.quantize(Decimal('0.01'))

    def __str__(self):
        return self.id_purchase_order_line
    
class GoodReceiptStatus(models.Model):

    name = models.CharField(max_length=200, verbose_name="Name")
    symbol = models.CharField(max_length=100, blank=True, verbose_name="Symbol")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Good Receipt Status"
        verbose_name_plural="Good Receipt Status"

    def __str__(self):
        return self.symbol

class GoodReceipt(models.Model):

    id_goods_receipt = models.CharField(max_length=10, verbose_name="ID Good Receipt Order Line")
    id_purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, verbose_name="ID Purchase Order")
    receipt_date = models.DateField(verbose_name="Receipt Date")

    status = models.ForeignKey(GoodReceiptStatus, default=1, on_delete=models.PROTECT, verbose_name="Status")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Good Receipt"
        verbose_name_plural="Good Receipts"

    def __str__(self):
        return self.id_goods_receipt
    
class LinesGoodsReceipt(models.Model): 

    id_goods_receipt_line = models.CharField(max_length=10, verbose_name="ID Goods Receipt Line")
    id_goods_receipt = models.ForeignKey(GoodReceipt, default=1, on_delete=models.PROTECT, verbose_name="Good Receipt", related_name="lines")
    id_purchase_order_line = models.ForeignKey(LinesPurchaseOrder, on_delete=models.PROTECT, verbose_name="Purchase Order Line")
    id_material = models.ForeignKey(Material, default=1, on_delete=models.PROTECT, verbose_name="Material")
    received_quantity = models.IntegerField(default=0, verbose_name="Received Quantity")
    inventory_movement_ref = models.CharField(max_length=10, blank=True, null=True, verbose_name="Inventory Movement ID")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Goods Receipt"
        verbose_name_plural="Lines Goods Receipts"

    def __str__(self):
        return self.id_goods_receipt_line
    
class PurchaseInvoice(models.Model):

    id_invoice = models.CharField(max_length=10, verbose_name="ID Purchase Invoice")
    id_purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, verbose_name="Purchase Order Ref")
    invoice_date = models.DateField(auto_now_add=True, verbose_name="invoice Date")
    total_amount = models.FloatField(verbose_name='Total Amount', default=0.0)
    currency_invoice = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Purchase invoice"
        verbose_name_plural="Purchase Invoices"

    def __str__(self):
        return self.id_invoice
    
class LinesPurchaseInvoice(models.Model): 

    id_invoice_line = models.CharField(max_length=10, verbose_name="ID Invoice Line")
    id_purchase_invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, verbose_name="Purchase Invoice", related_name="lines")
    id_purchase_order_line = models.ForeignKey(LinesPurchaseOrder, on_delete=models.PROTECT, verbose_name="Purchase Order Line")
    price = models.FloatField(verbose_name="Unit Price")
    currency_invoice_line = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")
    quantity = models.IntegerField(verbose_name="Invoiced Quantity")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Purchase Invoice"
        verbose_name_plural="Lines Purchase Invoices"

    def __str__(self):
        return self.id_invoice_line