from collections import defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import InventoryMovements, Stock


class Command(BaseCommand):
    help = "Reconstruye la tabla Stock a partir de InventoryMovements"

    @transaction.atomic
    def handle(self, *args, **kwargs):

        self.stdout.write("Borrando Stock...")

        Stock.objects.all().delete()

        balances = defaultdict(int)
        last_price = defaultdict(lambda: Decimal("0"))

        movements = (
            InventoryMovements.objects
            .select_related(
                "id_material",
                "inventory_status",
            )
            .order_by("created_at", "id_inventory_movement")
        )

        total = movements.count()

        self.stdout.write(f"Procesando {total} movimientos...")

        for mov in movements:

            key = (
                mov.id_material_id,
                mov.inventory_status_id,
            )

            balances[key] += mov.quantity
            last_price[key] = mov.price or Decimal("0")

            Stock.objects.update_or_create(
                id_material=mov.id_material,
                inventory_status=mov.inventory_status,
                date=mov.created_at.date(),
                defaults={
                    "quantity": balances[key],
                    "avg_price_usd": last_price[key],
                }
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Stock reconstruido correctamente ({Stock.objects.count()} registros)."
            )
        )
