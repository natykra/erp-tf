from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import InventoryMovements
from sales.models import LinesSaleOrder, LinesSalesDelivery


class Command(BaseCommand):
    help = "Vincula movimientos históricos de venta con líneas de venta"

    @transaction.atomic
    def handle(self, *args, **options):

        # -------- VTA --------

        movements = InventoryMovements.objects.filter(
            sale_order_line__isnull=True,
            id_inventory_movement__startswith="VTA"
        )

        linked = 0
        not_found = 0

        for mov in movements:

            try:
                parts = mov.id_inventory_movement.split("-")

                sale_order_id = parts[2]
                line_number = parts[3]

                line_id = f"{sale_order_id}-{line_number.zfill(3)}"

                line = LinesSaleOrder.objects.get(
                    id_sale_order_line=line_id
                )

                print(
                    "VTA OK:",
                    mov.id_inventory_movement,
                    "->",
                    line.id_sale_order_line
                )

                mov.sale_order_line = line
                mov.save(update_fields=["sale_order_line"])

                linked += 1

            except Exception as e:
                print(
                    "VTA ERROR:",
                    mov.id_inventory_movement,
                    e
                )
                not_found += 1


        # -------- DSP --------

        deliveries = InventoryMovements.objects.filter(
            sale_order_line__isnull=True,
            id_inventory_movement__startswith="DSP"
        )

        linked_dsp = 0
        not_found_dsp = 0

        for mov in deliveries:

            try:
                parts = mov.id_inventory_movement.split("-")

                delivery_id = parts[2]
                line_number = parts[3]

                delivery_line_id = (
                    f"{delivery_id}-{line_number.zfill(3)}"
                )

                delivery_line = LinesSalesDelivery.objects.get(
                    id_sales_delivery_line=delivery_line_id
                )

                print(
                    "DSP OK:",
                    mov.id_inventory_movement,
                    "->",
                    delivery_line.id_sales_order_line.id_sale_order_line
                )

                # todavía en prueba
                # mov.sale_order_line = delivery_line.id_sales_order_line
                # mov.save(update_fields=["sale_order_line"])
                mov.sale_order_line = delivery_line.id_sales_order_line
                mov.save(update_fields=["sale_order_line"])

                linked_dsp += 1

            except Exception as e:
                print(
                    "DSP ERROR:",
                    mov.id_inventory_movement,
                    e
                )
                not_found_dsp += 1


        print("==========")
        print("VTA encontrados:", linked)
        print("VTA no encontrados:", not_found)
        print("DSP encontrados:", linked_dsp)
        print("DSP no encontrados:", not_found_dsp)