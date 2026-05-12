from django.db import models
from django.conf import settings
from core.models import Country, Currency, Status

class AccountNature(models.Model):
    id_account_nature = models.CharField(verbose_name="Account Nature ID", max_length=10, primary_key=True)
    name = models.CharField(verbose_name="Name", max_length=50)
    symbol = models.CharField(verbose_name="Symbol", max_length=10)
    effect_on_balance = models.TextField(verbose_name="Effect on Balance")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Account Nature"
        verbose_name_plural="Account Natures"
    
    def __str__(self):
        return self.name
    
class AccountGroup(models.Model):
    id_account_group = models.CharField(verbose_name="Account Group ID", max_length=10, primary_key=True)
    name = models.CharField(verbose_name="Name", max_length=50)
    code_prefix = models.CharField(verbose_name="Code Prefix", max_length=10)
    description = models.TextField(verbose_name="Description", blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Account Group"
        verbose_name_plural="Account Groups"
    
    def __str__(self):
        return self.name
    
class AccountType(models.Model):
    id_account_type = models.CharField(verbose_name="Account Type ID", max_length=10, primary_key=True)
    name = models.CharField(verbose_name="Name", max_length=50)
    description = models.TextField(verbose_name="Description", blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Account Type"
        verbose_name_plural="Account Types"
    
    def __str__(self):
        return self.name
    
class AccountAccount(models.Model):
    id_account = models.CharField(verbose_name="Account ID", max_length=10, primary_key=True)
    name = models.CharField(verbose_name="Name", max_length=100)
    code = models.CharField(verbose_name="Code", max_length=20)
    description = models.TextField(verbose_name="Description", blank=True)
    account_type = models.ForeignKey(AccountType, verbose_name="Account Type", on_delete=models.PROTECT)
    account_group = models.ForeignKey(AccountGroup, verbose_name="Account Group", on_delete=models.PROTECT)
    nature = models.ForeignKey(AccountNature, verbose_name="Account Nature", on_delete=models.PROTECT)
    currency_id = models.ForeignKey(Currency, verbose_name="Currency ID", on_delete=models.PROTECT)
    country_id = models.ForeignKey(Country, verbose_name="Country ID", on_delete=models.PROTECT)
    is_control_account = models.BooleanField(verbose_name="Is Control Account", default=False)
    parent_account = models.ForeignKey('self', verbose_name="Parent Account", on_delete=models.SET_NULL, null=True, blank=True)

    status = models.ForeignKey(Status, default=1, on_delete=models.PROTECT, verbose_name="Status")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Account"
        verbose_name_plural="Accounts"
    
    def __str__(self):
        return f"{self.code} - {self.name}"
    
class Journal(models.Model):

    id_journal = models.CharField(verbose_name="Journal ID", max_length=10, primary_key=True)
    group_journal = models.CharField(verbose_name="Group Journal ID", max_length=10)
    reference = models.CharField(verbose_name="Reference", max_length=100)
    id_account = models.ForeignKey(AccountAccount, verbose_name="Account ID", on_delete=models.PROTECT)
    credit = models.FloatField(verbose_name="Credit", default=0.0)
    debit = models.FloatField(verbose_name="Debit", default=0.0)
    currency = models.ForeignKey(Currency, verbose_name="Currency", on_delete=models.PROTECT)

    description = models.TextField(verbose_name='Description', blank=True)

    status = models.ForeignKey(Status, default=1, on_delete=models.PROTECT, verbose_name="Status")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Journal"
        verbose_name_plural="Journals"
    
    def __str__(self):
        return self.id_journal
    
class Payment(models.Model):
    TYPES = [('Customer', 'Cobro Cliente'), ('Supplier', 'Pago a Proveedor')]
    
    id_payment = models.CharField(max_length=10, verbose_name="ID Payment")
    payment_type =  models.CharField(max_length=10, choices=TYPES)
    payment_date = models.DateField(verbose_name="Payment Date")
    
    id_customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, null=True, blank=True, verbose_name="Customer")
    id_supplier = models.ForeignKey('suppliers.Supplier', on_delete=models.PROTECT, null=True, blank=True, verbose_name="Supplier")
    
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, verbose_name="Currency", default=1)
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=6, default=1.0, verbose_name="FX")
    total_amount = models.DecimalField(max_digits=19, decimal_places=4)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name="Payment"
        verbose_name_plural="Payments"
    
    def __str__(self):
        return f"{self.id_payment} - {self.payment_type}"
    
class PaymentDetail(models.Model):
    METHODS = [('Cash', 'Efectivo'), ('TRANSFER', 'Transferencia'), ('CHECK', 'Cheque')]

    payment = models.ForeignKey(Payment, related_name='details', on_delete=models.CASCADE)
    method = models.CharField(max_length=15, choices=METHODS)
    amount=models.DecimalField(max_digits=19, decimal_places=4)

    bank = models.CharField(max_length=100, blank=True, null=True)
    serial_number = models.CharField(max_length=15, blank=True,null=True)
    due_date = models.DateField(null=True, blank=True)
    
