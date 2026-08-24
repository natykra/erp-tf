from decimal import Decimal

from .models import Stock


def get_current_wac(material):

    stock = (
        Stock.objects.filter(
            id_material=material,
            inventory_status__code="ON_HAND"
        )
        .order_by("-date")
        .first()
    )

    return stock.avg_price_usd if stock else Decimal("0")