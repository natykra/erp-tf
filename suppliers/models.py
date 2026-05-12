from django.db import models
from django.conf import settings
from core.models import Country, Currency, Status


class Supplier(models.Model):

    id_supplier = models.CharField(max_length=50, primary_key=True, unique=True, verbose_name='Supplier ID')
    name = models.CharField(max_length=100, verbose_name='Name')
    legal_name = models.CharField(max_length=150, null=True, blank=True, verbose_name='Legal Name',)
    tax_id = models.CharField(max_length=30, null=True, blank=True, verbose_name='Tax ID')
    country = models.ForeignKey(Country, default=1, on_delete=models.PROTECT, verbose_name='Country')
    state_province = models.CharField(max_length=60,null=True, blank=True, verbose_name='State/Province')
    zip_code = models.IntegerField(null=True, blank=True, verbose_name="Zip Code")
    contact_name = models.CharField(max_length=150,null=True, blank=True, verbose_name='Contact name')
    contact_role = models.CharField(max_length=150,null=True, blank=True, verbose_name='Contact role')
    category = models.CharField(max_length=150, null=True, blank=True,verbose_name='Category')
    payment_terms = models.CharField(max_length=150,null=True, blank=True, verbose_name='Payment terms')
    currency = models.ForeignKey(Currency,default=1,on_delete=models.PROTECT, verbose_name='Currency')
     
    status = models.ForeignKey(Status,default=1, on_delete=models.PROTECT, verbose_name='Status')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null =True)

    class Meta:
        verbose_name = "Supplier"
        verbose_name_plural = "Suppliers"

    def save(self, *args, **kwargs):
        if self.id_supplier:
            self.id_supplier = self.id_supplier.strip()

        if not self.id_supplier:
            last_supplier = Supplier.objects.all().order_by('id_supplier').last()
            if not last_supplier:
                self.id_supplier = 'SUPP-001'
            else:
                last_id = last_supplier.id_supplier
                try:
                    last_number = int(last_id.split('-')[1])
                    self.id_supplier = f'SUPP-{last_number + 1:03d}'
                except (IndexError, ValueError):
                    self.id_supplier = 'SUPP-001'
        
        super(Supplier, self).save(*args,**kwargs)

    @property
    def display_name(self):
        return self.legal_name if self.legal_name else self.name

        super().save(*args, **kwargs)
    
    def __str__(self):
        return self.name


