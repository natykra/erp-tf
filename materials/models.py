from django.db import models
from django.conf import settings
from core.models import Status
from datetime import timedelta
from django.utils import timezone

class MaterialType(models.Model):

    name = models.CharField(max_length=40, unique=True, blank=True, null=True, verbose_name='Material Trype Name')

    class Meta:
        verbose_name = 'Material Type'
        verbose_name_plural = 'Material Types'

    def __str__(self):
        return self.name

class Linea(models.Model):

    name = models.CharField(max_length=50, unique=True,verbose_name='Linea Name')
    symbol = models.CharField(max_length=10, verbose_name = 'Linea Symbol')

    class Meta:
        verbose_name = 'Linea'
        verbose_name_plural = 'Lineas'

    def __str__(self):
        return self.name

class Material(models.Model):

    id_material = models.CharField(max_length=50, primary_key=True, unique=True, verbose_name='Material ID')
    linea = models.ForeignKey(Linea,on_delete=models.PROTECT ,verbose_name='Linea Name')
    name = models.CharField(max_length=100, verbose_name='Name')
    description = models.TextField(max_length=250, blank=True, verbose_name='Description')
    material_type = models.ForeignKey(MaterialType, on_delete=models.PROTECT, verbose_name='Material type')

    notify_low_stock = models.BooleanField(default=False, verbose_name="Low Stock Notify")
    min_stock_threshold= models.PositiveBigIntegerField(default=0, verbose_name="Min Stock Threshold")

    status = models.ForeignKey(Status,default=1, on_delete=models.PROTECT, verbose_name='Status')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null =True)

    class Meta:
        verbose_name = "Material"
        verbose_name_plural = "Materials"

    def save(self, *args, **kwargs):
        if not self.id_material:
            prefix = f"{self.linea.symbol.strip().upper()}-"

            last_material = Material.objects.filter(
            id_material__startswith=prefix
            ).order_by('id_material').last()

            if not last_material:
                self.id_material = f'{prefix}001'
            else:
                try:
                    last_id_str = last_material.id_material
                    last_number_part = last_id_str.split('-')[-1]
                    next_number = int(last_number_part) + 1
                    self.id_material = f'{prefix}{next_number:03d}'
                except (IndexError, ValueError):
                    self.id_material = f'{prefix}001'

        super().save(*args, **kwargs)

    def __str__(self):
        return self.id_material

    @property
    def current_stock(self):
        """Stock libre en estantería (ON_HAND), último saldo."""
        from inventory.models import Stock
        row = (
            Stock.objects.filter(id_material=self, inventory_status__code='ON_HAND')
            .order_by('-date')
            .values_list('quantity', flat=True)
            .first()
        )
        return row or 0

    @property
    def actual_stock(self):
        return self.current_stock

    @property
    def status_real(self):
        if self.status.name == 'Inactivo':
            return 'Inactivo'
        one_month_ago = timezone.now() - timedelta(days=30)
        if self.current_stock > 0 or self.created_at >= one_month_ago:
            return 'Activo'
        return 'Inactivo'

    @property
    def is_below_threshold(self):
        return self.current_stock <= self.min_stock_threshold

#    @property
#    def status_real(self):
#        if self.status.name == 'Inactivo':
#            return 'Inactivo'
#        one_month_ago = timezone.now() - timedelta(days=30)
#        if self.current_stock > 0 or self.created_at >= one_month_ago:
#            return 'Activo'
#        return 'Inactivo'

#    @property
#    def is_below_threshold(self):
#        return self.actual_stock <= self.min_stock_threshold