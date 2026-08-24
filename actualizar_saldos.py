import os
import django
import pandas as pd
from django.db import transaction



os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'erp_og.settings')
django.setup()

from customers.models import Customer 

def actualizar_saldos():
    df = pd.read_csv('saldos.csv', sep=';')
    
   
    clientes_a_actualizar = []
    
    for _, fila in df.iterrows():
        try:
            cliente = Customer.objects.get(id_customer=str(fila['id_customer']))
            
            if float(cliente.initial_balance) != float(fila['initial_balance']):
                cliente.initial_balance = fila['initial_balance']
                clientes_a_actualizar.append(cliente)
        except Customer.DoesNotExist:
            print(f"Cliente con ID {fila['id_customer']} no encontrado. Saltando...")

    if clientes_a_actualizar:
        with transaction.atomic():
            Customer.objects.bulk_update(clientes_a_actualizar, ['initial_balance'])
        print(f"Éxito: Se actualizaron {len(clientes_a_actualizar)} clientes.")
    else:
        print("No se realizaron cambios (todos los saldos coinciden).")

if __name__ == "__main__":
    actualizar_saldos()
