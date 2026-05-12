from django import forms
from .models import Supplier

class SupplierForm(forms.ModelForm):

    class Meta:
        model = Supplier
        fields = ['id_supplier', 'name', 'legal_name','tax_id', 'country', 'state_province', 'zip_code',
                  'contact_name', 'contact_role','category', 'payment_terms', 'currency','status']
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args,**kwargs)
        self.fields['name'].required = True
        self.fields['country'].required = True
        self.fields['currency'].required = True
        self.fields['status'].required = True
        self.fields['id_supplier'].required = False
        
class CsvUploadForm(forms.Form):
    csv_file=forms.FileField(
        label='Proveedores Archivos CSV',
        help_text='El archivo debe contener encabezados que coincidan con el archivo del modelo.'
    )