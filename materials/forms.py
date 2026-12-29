from django import forms
from .models import Material

class MaterialForm(forms.ModelForm):

    class Meta:
        model = Material
        fields = ['linea', 'name', 'description', 'material_type',
                  'notify_low_stock', 'min_stock_threshold', 'status']
        widgets = {
            'notify_low_stock': forms.CheckboxInput(attrs={'class': 'rounded text-indigo-600 focus:ring-indigo-500'}),
            'min_stock_threshold': forms.NumberInput(attrs={'class': 'block w-full rounded-md border-gray-300 shadow-sm focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        #self.fields['material_type'].required = False

class CsvUploadForm(forms.Form):
    csv_file=forms.FileField(
        label='Productos Archivo CSV',
        help_text='El archivo debe contener encabezados que coincidan con el archivo del modelo.'
    )