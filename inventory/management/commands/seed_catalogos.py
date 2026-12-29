"""
Crea (o alinea) los catálogos que el código de las vistas espera encontrar.

    python manage.py seed_catalogos

Es idempotente: se puede correr todas las veces que haga falta.
Los catálogos viejos cargados por el simulador (REC, ENT, Recibida, Abierta, Facturada...) se
RENOMBRAN en lugar de duplicarse, así no quedan opciones huérfanas en los filtros.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import InventoryStatus, MovementType
from purchases.models import GoodReceiptStatus, OrderStatus
from sales.models import SaleSentStatus, SaleStatus, TaxCondition

INVENTORY_STATUSES = [
    ("ON_HAND", "Disponible", "En estantería, libre para vender"),
    ("INCOMING", "En tránsito / pendiente de ingreso", "Comprado (OC emitida) y todavía no recibido"),
    ("RESERVED", "Reservado", "Vendido sin stock: espera mercadería que está por llegar"),
    ("OUTGOING", "Pendiente de despacho", "Separado para un cliente, falta despachar"),
    ("DELIVERED", "Entregado", "Entregado al cliente"),
]

# (symbol, name, affects_wac, symbol viejo a renombrar)
MOVEMENT_TYPES = [
    ("COM", "Recepción de compra", True, "REC"),
    ("VTA", "Venta / despacho", False, "ENT"),
    ("INC", "Compra en tránsito (OC)", False, None),
    ("ADJ+", "Ajuste positivo", False, None),
    ("ADJ-", "Ajuste negativo", False, None),
    ("STK_INI", "Stock inicial", True, None),
    ("PERDIDA", "Pérdida / merma", False, None),
    ("USO_INT", "Uso interno", False, None),
    ("COM_DEV", "Devolución a proveedor", False, None),
]

# (symbol, nombre, symbol/nombre viejo a renombrar)
PURCHASE_ORDER_STATUS = [
    ("CONFIRMADO", "Confirmado", "Abierta"),
    ("PARCIALMENTE_RECIBIDO", "Parcialmente recibido", None),
    ("RECIBIDO", "Recibido", None),
    ("IMPUTADO", "Facturado (pendiente de recibir)", None),
    ("CERRADO", "Cerrado", "Recibida"),
]
GOODS_RECEIPT_STATUS = [("COMPLETADO", "Completado", "Recibido")]
SALE_STATUS = [
    ("CONFIRMADO", "Confirmado", None),
    ("PARCIALMENTE_ENVIADO", "Parcialmente enviado", None),
    ("ENVIADO", "Enviado", None),
    ("IMPUTADO", "Facturado (pendiente de enviar)", None),
    ("CERRADO", "Cerrado", "Facturada"),
]
SALE_SENT_STATUS = [("ENVIADO", "Enviado", "Entregado")]


class Command(BaseCommand):
    help = "Crea/alinea tipos de movimiento, estados de inventario y estados de documentos."

    @transaction.atomic
    def handle(self, *args, **opts):
        log = lambda m: self.stdout.write(m)

        for code, name, desc in INVENTORY_STATUSES:
            obj, created = InventoryStatus.objects.get_or_create(code=code, defaults={"name": name, "description": desc})
            if created:
                log(f"+ InventoryStatus {code}")
            elif not obj.description:
                obj.description = desc
                obj.save()

        for symbol, name, wac, legacy in MOVEMENT_TYPES:
            obj = MovementType.objects.filter(symbol=symbol).first()
            if not obj and legacy:
                obj = MovementType.objects.filter(symbol=legacy).first()
                if obj:
                    obj.symbol, obj.name, obj.affects_wac = symbol, name, wac
                    obj.save()
                    log(f"~ MovementType {legacy} renombrado a {symbol}")
                    continue
            if not obj:
                MovementType.objects.create(symbol=symbol, name=name, affects_wac=wac)
                log(f"+ MovementType {symbol}")

        for Model, wanted in (
            (OrderStatus, PURCHASE_ORDER_STATUS),
            (GoodReceiptStatus, GOODS_RECEIPT_STATUS),
            (SaleStatus, SALE_STATUS),
            (SaleSentStatus, SALE_SENT_STATUS),
        ):
            for symbol, name, legacy in wanted:
                if Model.objects.filter(symbol=symbol).exists():
                    continue
                old = Model.objects.filter(symbol__iexact=legacy).first() if legacy else None
                if old:
                    old.symbol, old.name = symbol, name
                    old.save()
                    log(f"~ {Model.__name__} '{legacy}' renombrado a {symbol}")
                else:
                    Model.objects.create(symbol=symbol, name=name)
                    log(f"+ {Model.__name__} {symbol}")

        if not TaxCondition.objects.exists():
            TaxCondition.objects.create(name="Sin impuesto", symbol="SI", value=Decimal("0"))
            log("+ TaxCondition SI")

        log("Catálogos OK")
