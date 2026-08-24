from django.core.management.base import BaseCommand
from django.db.models import Sum

from sales.models import LinesSaleOrder, LinesSalesDelivery


class Command(BaseCommand):

    help = "Reconstruye sent_quantity de líneas de venta desde entregas reales"


    def handle(self, *args, **kwargs):

        total = 0

        lines = LinesSaleOrder.objects.select_related(
            "id_material",
            "id_sale_order"
        )

        for line in lines:

            delivered = (
                LinesSalesDelivery.objects
                .filter(
                    id_sales_order_line=line
                )
                .aggregate(
                    total=Sum("sent_quantity")
                )["total"]
                or 0
            )

            if line.sent_quantity != delivered:

                self.stdout.write(
                    f"Venta {line.id_sale_order.id_sale_order} | "
                    f"{line.id_material.id_material} | "
                    f"{line.sent_quantity} -> {delivered}"
                )

                line.sent_quantity = delivered
                line.save(
                    update_fields=[
                        "sent_quantity"
                    ]
                )

                total += 1


        self.stdout.write(
            self.style.SUCCESS(
                f"OK. {total} líneas actualizadas."
            )
        )