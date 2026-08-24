from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from inventory.models import Stock
from django.contrib.auth import get_user_model

from sales.models import LinesSaleOrder

from inventory.models import (
    InventoryMovements,
    InventoryStatus,
    MovementType,
    Currency,
)

from inventory.services import apply_inventory_movement


class Command(BaseCommand):
    help = "Reconstruye movimientos pendientes de ventas"


    @transaction.atomic
    def handle(self, *args, **kwargs):

        self.stdout.write("Eliminando movimientos VTA pendientes...")

        InventoryMovements.objects.filter(
            movement_type__symbol="VTA"
        ).delete()


        st_on_hand = InventoryStatus.objects.get(
            code="ON_HAND"
        )

        st_outgoing = InventoryStatus.objects.get(
            code="OUTGOING"
        )

        st_reserved = InventoryStatus.objects.get(
            code="RESERVED"
        )

        mov_vta = MovementType.objects.get(
            symbol="VTA"
        )

        currency = Currency.objects.first()

        User = get_user_model()
        user = User.objects.first()

        lines = LinesSaleOrder.objects.filter(
            sent_quantity__lt=F("quantity")
        ).select_related(
            "id_material",
            "id_sale_order"
        )


        for line in lines:

            pending = line.quantity - line.sent_quantity

            if pending <= 0:
                continue


            stock = (
                Stock.objects.filter(
                    id_material=line.id_material,
                    inventory_status=st_on_hand
                )
                .order_by("-date")
                .first()
            )

            available = stock.quantity if stock else 0


            from_stock = min(
                available,
                pending
            )


            if from_stock > 0:

                apply_inventory_movement(
                    movement_id=f"VTA-OUT-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=line.id_material,
                    quantity=-from_stock,
                    movement_type=mov_vta,
                    inventory_status=st_on_hand,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )


                apply_inventory_movement(
                    movement_id=f"VTA-OUTGOING-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=line.id_material,
                    quantity=from_stock,
                    movement_type=mov_vta,
                    inventory_status=st_outgoing,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )


            missing = pending - from_stock


            if missing > 0:

                apply_inventory_movement(
                    movement_id=f"VTA-RES-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=line.id_material,
                    quantity=missing,
                    movement_type=mov_vta,
                    inventory_status=st_reserved,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )


        self.stdout.write(
            self.style.SUCCESS(
                "Movimientos pendientes reconstruidos."
            )
        )