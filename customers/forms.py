from django import forms
from .models import Customer

class CustomerForm(forms.ModelForm):

    def __init__(self, *args, **kwargs):
        super(CustomerForm, self).__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['id_customer'].required = False
            self.fields['id_customer'].widget.attrs['readonly'] = True
            self.fields["initial_balance"].required = False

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

