from django import forms
from .models import InventoryMovements, MovementType

MANUAL_MOVEMENT_SYMBOLS = ('PERDIDA', 'USO_INT', 'STK_INI')

class InventoryMovementForm(forms.ModelForm):

    class Meta:
        model = InventoryMovements
        fields = ['movement_type', 'id_material','quantity','description']
        labels = {
            'movement_type': 'Tipo de Movimiento',
            'id_material': 'ID Producto',
            'quantity': 'Cantidad',
            'description': 'Descripcion / Motivo',
        }

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)

        self.fields['movement_type'].queryset = MovementType.objects.filter(symbol__in=MANUAL_MOVEMENT_SYMBOLS)
        css_class = "w-full text-xs px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#233b6e]"

        for name, field in self.fields.items():
            field.widget.attrs.update({'class':css_class})
            if name == 'description':
                field.widget.attrs.update({'rows':'3'})

    def clean(self):
        data = super().clean()
        m_type = data.get('movement_type')
        symbol = m_type.symbol if m_type else None

        validations = {
            'USO_INT' : [('description', 'Se requiere una justificacion para el consumo interno.')],
            'PERDIDA': [('description', 'Una descripcion es requerida en caso de perdida.')],
        }

        if symbol in validations:
            for field, msg in validations[symbol]:
                if not data.get(field):
                    self.add_error(field,msg)

        return data