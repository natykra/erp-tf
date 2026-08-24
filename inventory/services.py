from decimal import Decimal

from django.utils import timezone
from django.db import transaction, models

from .models import InventoryMovements, Stock


@transaction.atomic
def apply_inventory_movement(
    *,
    movement_id,
    material,
    movement_type,
    inventory_status,
    quantity,
    currency,
    user,
    price=None,
    exchange_rate=Decimal("1.0"),
    sale_order_line=None,
    purchase_order_line=None,
):
    """
    Crea un movimiento de inventario y actualiza el stock del estado correspondiente.
    """

    # Último stock conocido para ese material/estado
    last_stock = (
        Stock.objects.filter(
        id_material=material,
        inventory_status=inventory_status
        )
        .order_by("-date")
        .first()
    )
    current_stock = (
       last_stock.quantity if last_stock else Decimal("0")
    )


    # Stock acumulado real del estado
    #current_stock = (
    #    Stock.objects.filter(
    #        id_material=material,
    #        inventory_status=inventory_status
    #    )
    #    .aggregate(total=models.Sum("quantity"))["total"]
    #    or 0
    #)

    #last_stock = (
    #    Stock.objects.filter(
    #        id_material=material,
    #        inventory_status=inventory_status
    #    )
    #    .order_by("-date")
    #    .first()
    #)


    if price is None:
        price = last_stock.avg_price_usd if last_stock else Decimal("0")

    print(
        Stock.objects.filter(
            id_material=material,
            inventory_status=inventory_status
        ).values("date", "quantity")
    )

    print("==========")
    print(material.id_material)
    print(inventory_status.code)

    print(
        list(
            Stock.objects.filter(
                id_material=material,
                inventory_status=inventory_status
            ).values(
                "date",
                "quantity"
            ).order_by("-date")[:5]
        )
    )

    #last_stock = (
    #    Stock.objects.filter(
    #        id_material=material,
    #        inventory_status=inventory_status
    #    )
    #    .order_by("-date")
    #    .first()
    #)

    print("LAST:", last_stock.quantity if last_stock else None)
    # Stock del día actual
    stock_today, created = Stock.objects.get_or_create(
        id_material=material,
        inventory_status=inventory_status,
        date=timezone.now().date(),
        defaults={
            #"quantity": last_stock.quantity if last_stock else 0,
            "quantity": current_stock,
            "avg_price_usd": price,
        },
    )
    print("==========")
    print("MATERIAL:", material.id_material)
    print("STATUS:", inventory_status.code)
    print("MOVIMIENTO:", quantity)
    print("LAST STOCK:", last_stock.quantity if last_stock else None)
    print("HOY:", stock_today.date)
    print("STOCK HOY:", stock_today.quantity)
    print("CREATED:", created)
    print("==========")

    print(
       "VALIDACION",
        material.id_material,
        inventory_status.code,
        "Stock:", stock_today.quantity,
        "Movimiento:", quantity,
    )
    # Validar que no quede stock negativo en estados físicos
    if (
        quantity < 0
        and inventory_status.code in ["ON_HAND","INCOMING","OUTGOING","RESERVED"]
        and stock_today.quantity < abs(quantity)
    ):
        raise ValueError(
            f"Stock insuficiente en {inventory_status.code}. "
            f"Disponible: {stock_today.quantity}"
        )

    # Actualizar cantidad
    #print("CREATED:", created)
    #print("ANTES:", stock_today.id, stock_today.date, stock_today.quantity)

    #stock_today.quantity += quantity
    stock_today.quantity = stock_today.quantity + quantity

    #print("DESPUES:", stock_today.quantity)

    stock_today.save()

    #print("GUARDADO")

    # Crear movimiento histórico
    movement = InventoryMovements.objects.create(
        id_inventory_movement=movement_id,
        id_material=material,
        quantity=quantity,
        movement_type=movement_type,
        inventory_status=inventory_status,
        price=price,
        currency=currency,
        exchange_rate=exchange_rate,
        sale_order_line=sale_order_line,
        purchase_order_line=purchase_order_line,
        created_by=user,
    )
	#test
    return movement

from collections import defaultdict

from .models import Stock
from sales.models import LinesSaleOrder

def rebuild_sale_movements():

    from django.contrib.auth import get_user_model

    from inventory.models import (
        InventoryStatus,
        MovementType,
        Currency,
    )

    balances = defaultdict(int)

    st_on_hand = InventoryStatus.objects.get(code="ON_HAND")
    st_outgoing = InventoryStatus.objects.get(code="OUTGOING")
    st_reserved = InventoryStatus.objects.get(code="RESERVED")
    st_delivered = InventoryStatus.objects.get(code="DELIVERED")

    mov_vta = MovementType.objects.get(symbol="VTA")

    currency = Currency.objects.first()

    user = get_user_model().objects.first()


    # Cargar stock base
    for stock in Stock.objects.select_related(
        "id_material",
        "inventory_status",
    ):

        balances[
            (
                stock.id_material_id,
                stock.inventory_status.code,
            )
        ] = stock.quantity


    lines = (
        LinesSaleOrder.objects
        .select_related(
            "id_sale_order",
            "id_material",
        )
        .order_by(
            "id_sale_order__created_at",
            "position",
        )
    )


    print(f"{lines.count()} líneas encontradas")


    for line in lines:

        material = line.id_material

        sent = line.sent_quantity or 0
        pending = line.quantity - sent


        #
        # 1) Entregado históricamente
        #
        if sent > 0:

            apply_inventory_movement(
                movement_id=f"VTA-OH-{line.id_sale_order.id_sale_order}-{line.position}",
                material=material,
                quantity=-sent,
                movement_type=mov_vta,
                inventory_status=st_on_hand,
                currency=currency,
                sale_order_line=line,
                user=user,
            )


            apply_inventory_movement(
                movement_id=f"VTA-DEL-{line.id_sale_order.id_sale_order}-{line.position}",
                material=material,
                quantity=sent,
                movement_type=mov_vta,
                inventory_status=st_delivered,
                currency=currency,
                sale_order_line=line,
                user=user,
            )


            balances[
                (
                    material.pk,
                    "ON_HAND",
                )
            ] -= sent



        #
        # 2) Pendiente de enviar
        #
        if pending > 0:

            available = balances[
                (
                    material.pk,
                    "ON_HAND",
                )
            ]


            from_stock = min(
                available,
                pending,
            )


            if from_stock > 0:

                apply_inventory_movement(
                    movement_id=f"VTA-OUT-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=material,
                    quantity=from_stock,
                    movement_type=mov_vta,
                    inventory_status=st_outgoing,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )

                apply_inventory_movement(
                    movement_id=f"VTA-OH-P-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=material,
                    quantity=-from_stock,
                    movement_type=mov_vta,
                    inventory_status=st_on_hand,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )


                balances[
                    (
                        material.pk,
                        "ON_HAND",
                    )
                ] -= from_stock



            remaining = pending - from_stock


            if remaining > 0:

                apply_inventory_movement(
                    movement_id=f"VTA-RES-{line.id_sale_order.id_sale_order}-{line.position}",
                    material=material,
                    quantity=remaining,
                    movement_type=mov_vta,
                    inventory_status=st_reserved,
                    currency=currency,
                    sale_order_line=line,
                    user=user,
                )