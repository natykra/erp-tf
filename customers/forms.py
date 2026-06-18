from django import forms
from .models import Customer

class CustomerForm(forms.ModelForm):

    class Meta:
        model = Customer
        fields = ['id_customer', 'legal_name', 'name', 'tax_id', 'country', 'state_province', 'city', 
                  'address', 'zip_code', 'phone', 'contact_name', 'contact_role','category', 'currency',
                   'seller', 'initial_balance', 'status']
        
class CsvUploadForm(forms.Form):
    csv_file=forms.FileField(
        label='Clientes Archivos CSV',
        help_text='El archivo debe contener encabezados que coincidan con el archivo del modelo.'
    )

