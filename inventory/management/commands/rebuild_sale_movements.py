from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import InventoryMovements
from inventory.services import rebuild_sale_movements


class Command(BaseCommand):
    help = "Reconstruye los movimientos históricos de ventas"

    @transaction.atomic
    def handle(self, *args, **kwargs):

        self.stdout.write("Eliminando movimientos VTA...")

        deleted, _ = InventoryMovements.objects.filter(
            movement_type__symbol="VTA"
        ).delete()

        self.stdout.write(f"Se eliminaron {deleted} movimientos.")

        self.stdout.write("Reconstruyendo stock base...")

        call_command("rebuild_stock")

        rebuild_sale_movements()