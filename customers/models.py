from django.db import models
from django.conf import settings
from core.models import Country, Currency, Status
from accounting.models import Journal
from django.db.models import Sum


class Seller(models.Model):

    name = models.CharField(max_length=50, unique=True,verbose_name='Seller Name')
    symbol = models.CharField(max_length=10, verbose_name = 'Seller Symbol')

    class Meta:
        verbose_name = 'Seller'
        verbose_name_plural = 'Selllers'

    def __str__(self):
        return self.name


class Customer(models.Model):

    id_customer = models.CharField(max_length=50, primary_key=True, unique=True, verbose_name='Customer ID')
    legal_name = models.CharField(max_length=150, null=True, blank=True, verbose_name='Legal Name')
    name = models.CharField(max_length=100, verbose_name='Name')
    tax_id = models.CharField(max_length=30, null=True, blank=True, verbose_name='Tax ID')
    country = models.ForeignKey(Country, default=1, on_delete=models.PROTECT, verbose_name='Country')
    state_province = models.CharField(max_length=60, null=True, blank=True,verbose_name='State/Province')
    city = models.CharField(max_length=100, null=True, blank=True,verbose_name='City')
    address = models.CharField(max_length=150, null=True, blank=True,verbose_name='Address')
    zip_code = models.IntegerField(null=True, blank=True,verbose_name="Zip Code")
    phone = models.IntegerField(null=True, blank=True,verbose_name="Phone")
    contact_name = models.CharField(max_length=150, null=True, blank=True,verbose_name='Contact name')
    contact_role = models.CharField(max_length=150, null=True, blank=True,verbose_name='Contact role')
    category = models.CharField(max_length=150, null=True, blank=True, verbose_name='Category')
    currency = models.ForeignKey(Currency,default=1,on_delete=models.PROTECT, verbose_name='Currency')

    has_credit_line = models.BooleanField(default=True, verbose_name='Credit Line')
    max_credit_amount = models.DecimalField(max_digits=19, decimal_places=2, default=0.00, verbose_name='Credit Limit')

    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, verbose_name='Seller')

    initial_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name='Saldo Inicial')

    status = models.ForeignKey(Status,default=1, on_delete=models.PROTECT, verbose_name='Status')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null =True)

    class Meta:
        verbose_name = "Customer"
        verbose_name_plural = "Customers"

    def save(self, *args, **kwargs):
        if self.id_customer:
            self.id_customer = self.id_customer.strip()

        if not self.id_customer:
            last = Customer.objects.all().order_by('id_customer').last()
            if not last:
                self.id_customer = 'CR-001'
            else:
                last_number = int(last.id_customer.split('-')[1])
                self.id_customer = f'CR-{last_number + 1:03d}'

        if not self.legal_name:
            self.legal_name = self.name

        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @property
    def current_balance(self):
        from sales.models import SaleInvoice
        from accounting.models import Payment

        def to_account(amount, from_currency, rate):
            amount = float(amount or 0)
            rate = float(rate or 0)
            if from_currency.pk == self.currency_id or rate <= 0:
                return amount
            if from_currency.symbol == 'USD' and self.currency.symbol == 'ARS':
                return amount * rate
            if from_currency.symbol == 'ARS' and self.currency.symbol == 'USD':
                return amount / rate
            return amount

        balance = float(self.initial_balance)

        for inv in SaleInvoice.objects.filter(id_sale_order__id_customer=self).select_related(
                'currency_invoice', 'id_sale_order'):
            balance += to_account(inv.total_amount, inv.currency_invoice, inv.id_sale_order.exchange_rate)

        for pay in Payment.objects.filter(id_customer=self, payment_type='Customer').select_related('currency'):
            balance -= to_account(pay.total_amount, pay.currency, pay.exchange_rate)

        return balance

#    def save(self, *args, **kwargs):
#
#        if not self.legal_name:
#            self.legal_name = self.name
#            super().save(*args, **kwargs)

#        if self.id_customer:
#            self.id_customer = self.id_customer.strip()

#        if not self.id_customer:
#            last = Customer.objects.all().order_by('id_customer').last()
#            if not last:
#                self.id_customer = 'CR-001'
#            else:
#                last_number = int(last.id_customer.split('-')[1])
#                self.id_customer = f'CR-{last_number + 1:03d}'
#        super().save(*args,**kwargs)

#    def __str__(self):
#        return self.name

#    @property
#    def current_balance(self):
#        from sales.models import SaleInvoice
#        from accounting.models import Payment

#        debits = SaleInvoice.objects.filter(id_sale_order__id_customer=self).aggregate(
#            total=Sum('total_amount'))['total'] or 0

#        credits = Payment.objects.filter(id_customer=self, payment_type='Customer').aggregate(
#            total=Sum('total_amount'))['total'] or 0

#        return float(debits) - float(credits)



