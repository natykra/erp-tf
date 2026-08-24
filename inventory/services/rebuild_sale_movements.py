from collections import defaultdict

from inventory.models import Stock
from sales.models import LinesSaleOrder


def rebuild_sale_movements():

    balances = defaultdict(int)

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

        sent = line.sent_quantity or 0
        pending = line.quantity - sent

        stock = balances[
            (
                line.id_material_id,
                "ON_HAND",
            )
        ]

        print(
            line.id_sale_order.id_sale_order,
            line.id_material.id_material,
            "Cantidad:",
            line.quantity,
            "Enviado:",
            sent,
            "Pendiente:",
            pending,
            "Stock:",
            stock,
        )