from django.core.management.base import BaseCommand

from inventory.services import rebuild_stock_from_movements


class Command(BaseCommand):
    help = "Reconstruye la tabla Stock (los 5 estados) a partir de InventoryMovements."

    def handle(self, *args, **kwargs):
        n = rebuild_stock_from_movements()
        self.stdout.write(self.style.SUCCESS(f"Stock reconstruido: {n} fotos."))
