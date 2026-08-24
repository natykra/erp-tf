from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from customers.models import Customer, Seller
from materials.models import Material, Linea
from core.models import Currency
from decimal import Decimal

class SaleStatus(models.Model):

    name = models.CharField(max_length=200, verbose_name="Name")
    symbol = models.CharField(max_length=100, blank=True, verbose_name="Symbol")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Sale Status"
        verbose_name_plural="Sale Status"

    def __str__(self):
        return self.symbol

class TaxCondition(models.Model):

    name = models.CharField(max_length=200, verbose_name="Name")
    symbol = models.CharField(max_length=10, blank=True, verbose_name="Symbol")
    value = models.DecimalField(max_digits=5, decimal_places=4)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Tax Status"
        verbose_name_plural="Tax Status"

    def __str__(self):
        return self.symbol

class ShippingMethod(models.Model):
    name = models.CharField(max_length=100, verbose_name="Name")
    symbol = models.CharField(max_length=50, blank=True, verbose_name="Symbol")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Shipping Method"
        verbose_name_plural="Shipping Methods"

    def __str__(self):
        return self.name

class SaleOrder(models.Model):

    id_sale_order = models.CharField(max_length=10, verbose_name="ID Sale Order")
    id_customer = models.ForeignKey(Customer,on_delete=models.PROTECT, verbose_name="Customer")
    issue_date = models.DateField(auto_now_add=True)
    id_seller = models.ForeignKey(Seller, on_delete=models.PROTECT, verbose_name="Seller")

    exchange_rate = models.DecimalField(max_digits=10, decimal_places=6, default=1.0, verbose_name="FX")

    status = models.ForeignKey(SaleStatus, default=1, on_delete=models.PROTECT, verbose_name="Status")

    delivery_date = models.DateField(verbose_name='Delivery Date')
    shipping_method = models.ForeignKey(ShippingMethod, on_delete=models.PROTECT, null=True, verbose_name="Shipping Method")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Sale Order"
        verbose_name_plural="Sale Orders"
    def __str__(self):
        return self.id_sale_order

class LinesSaleOrder(models.Model):

    id_sale_order_line = models.CharField(max_length=10, verbose_name="ID Sale Order Line")
    id_sale_order = models.ForeignKey(SaleOrder, default=1, on_delete=models.PROTECT, verbose_name="Sale Order", related_name="lines")
    id_material = models.ForeignKey(Material, default=1, on_delete=models.PROTECT, verbose_name="Material", related_name="material_sale_lines")
    position = models.IntegerField(default=1, verbose_name="Position")
    quantity = models.IntegerField(default=0, verbose_name="Quantity", validators=[MinValueValidator(1)])
    sent_quantity = models.IntegerField(default=0, verbose_name="Send Quantity")

    price = models.DecimalField(max_digits=19, decimal_places=4, verbose_name="Unit Price (calculated)")
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency", default=1)
    tax_condition = models.ForeignKey(TaxCondition, on_delete=models.PROTECT, verbose_name="Tax Condition", default=1)

    inventory_movement_ref = models.CharField(max_length=10, blank=True, null=True, verbose_name="Inventory Movement ID")
    cost_usd = models.DecimalField(max_digits=19,decimal_places=6,default=0,verbose_name="Unit Cost USD")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Sale Order"
        verbose_name_plural="Lines Sale Orders"

    @property
    def unitprice(self):
        return self.price.quantize(Decimal('0.01'))

    @property
    def totalprice(self):
        total = self.price * self.quantity
        return total.quantize(Decimal('0.01'))

    def __str__(self):
        return self.id_sale_order_line

class SaleSentStatus(models.Model):

    name = models.CharField(max_length=200, verbose_name="Name")
    symbol = models.CharField(max_length=100, blank=True, verbose_name="Symbol")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Sale Sent Status"
        verbose_name_plural="Sale Sent Status"

    def __str__(self):
        return self.symbol

class SaleDelivery(models.Model):

    id_sales_delivery = models.CharField(max_length=10, verbose_name="ID Sale Delivery Order Line")
    id_sale_order = models.ForeignKey(SaleOrder, on_delete=models.PROTECT, verbose_name="ID Sale Order")
    delivery_date = models.DateField(verbose_name="Delivery Date")

    status = models.ForeignKey(SaleSentStatus, default=1, on_delete=models.PROTECT, verbose_name="Status")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Sale Delivery"
        verbose_name_plural="Sale Deliveries"

    def __str__(self):
        return self.id_sales_delivery

class LinesSalesDelivery(models.Model):

    id_sales_delivery_line = models.CharField(max_length=10, verbose_name="ID Sales Delivery Line")
    id_sales_delivery = models.ForeignKey(SaleDelivery, default=1, on_delete=models.PROTECT, verbose_name="Sale Delivery", related_name="lines")
    id_sales_order_line = models.ForeignKey(LinesSaleOrder, on_delete=models.PROTECT, verbose_name="Sale Order Line")
    id_material = models.ForeignKey(Material, default=1, on_delete=models.PROTECT, verbose_name="Material")
    sent_quantity = models.IntegerField(default=0, verbose_name="Sent Quantity")
    inventory_movement_ref = models.CharField(max_length=10, blank=True, null=True, verbose_name="Inventory Movement ID")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Sales Delivery"
        verbose_name_plural="Lines Sales Deliveries"

    def __str__(self):
        return self.id_sales_delivery_line

class SaleInvoice(models.Model):

    id_invoice = models.CharField(max_length=10, verbose_name="ID Sale Invoice")
    id_sale_order = models.ForeignKey(SaleOrder, on_delete=models.PROTECT, verbose_name="Sale Order Ref")
    invoice_date = models.DateField(auto_now_add=True, verbose_name="Inovice Date")
    total_amount = models.FloatField(verbose_name='Total Amount', default=0.0)
    currency_invoice = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Sale Inovice"
        verbose_name_plural="Sale Inovices"

    def __str__(self):
        return self.id_invoice

class LinesSaleInovice(models.Model):

    id_invoice_line = models.CharField(max_length=10, verbose_name="ID Invoice Line")
    id_sale_invoice = models.ForeignKey(SaleInvoice, on_delete=models.PROTECT, verbose_name="Sale Invoice", related_name="lines")
    id_sale_order_line = models.ForeignKey(LinesSaleOrder, on_delete=models.PROTECT, verbose_name="Sale Order Line")
    price = models.FloatField(verbose_name="Unit Price")
    currency_invoice_line = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency")
    quantity = models.IntegerField(verbose_name="Invoiced Quantity")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Lines Sale Invoice"
        verbose_name_plural="Lines Sale Invoices"

    def __str__(self):
        return self.id_invoice_line

