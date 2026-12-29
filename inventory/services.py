"""
Servicios de inventario.

MODELO DE STOCK (5 estados, todos en la tabla Stock, una foto por material/estado/día):

    INCOMING   comprado, todavía no llegó            (se crea con la OC)
    ON_HAND    en estantería, libre                   (se crea con la recepción)
    RESERVED   vendido sin stock: espera mercadería   (venta > ON_HAND)
    OUTGOING   separado para un cliente, sin despachar (venta con stock / reserva cubierta por una recepción)
    DELIVERED  entregado al cliente                   (se crea con el despacho)

Circuito:
    OC               ->  INCOMING  +q
    Recepción        ->  INCOMING -q ; ON_HAND +q   (si hay RESERVED: RESERVED -x ; OUTGOING +x y el resto a ON_HAND)
    Venta            ->  ON_HAND -x ; OUTGOING +x    (lo que no hay en ON_HAND:  RESERVED +r)
    Despacho         ->  OUTGOING -q ; DELIVERED +q

Regla de costo (PMP en USD, Stock.avg_price_usd):
    - al AUMENTAR un estado, el PMP se recalcula ponderado con el costo unitario USD del movimiento;
    - al DISMINUIR, el PMP no cambia.
    El mismo criterio usa rebuild_stock_from_movements(), por eso Stock siempre se puede reconstruir.
"""
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import InventoryMovements, Stock

NO_NEGATIVE = {"ON_HAND", "INCOMING", "OUTGOING", "RESERVED"}
OPENING_DATE = date(2025, 12, 31)


def unit_cost_usd(price, currency, exchange_rate):
    """Costo unitario en USD de un movimiento (None si no hay precio informado)."""
    if price is None:
        return None
    p = Decimal(str(price))
    if p == 0:
        return None
    if currency is not None and getattr(currency, "symbol", "USD") != "USD":
        fx = Decimal(str(exchange_rate or 1))
        if fx > 0:
            p = p / fx
    return p


def next_avg(q0, avg0, delta, cost):
    """PMP después de aplicar `delta` unidades a un saldo (q0, avg0)."""
    q0, avg0 = Decimal(q0), Decimal(avg0)
    if delta > 0 and cost is not None:
        if q0 > 0:
            return ((q0 * avg0) + (Decimal(delta) * cost)) / (q0 + Decimal(delta))
        return cost
    return avg0


def _stock_today(material, status):
    last = (
        Stock.objects.filter(id_material=material, inventory_status=status)
        .order_by("-date")
        .first()
    )
    today = timezone.localdate()
    row, _ = Stock.objects.get_or_create(
        id_material=material,
        inventory_status=status,
        date=today,
        defaults={
            "quantity": last.quantity if last else 0,
            "avg_price_usd": last.avg_price_usd if last else Decimal("0"),
        },
    )
    return row, last


def _apply_delta(material, status, delta, cost=None, allow_negative=False):
    """Suma `delta` a la foto de HOY de (material, estado) y recalcula el PMP."""
    row, _ = _stock_today(material, status)
    if (
        delta < 0
        and not allow_negative
        and status.code in NO_NEGATIVE
        and row.quantity < abs(delta)
    ):
        raise ValueError(
            f"Stock insuficiente de {material.id_material} en {status.code}. "
            f"Disponible: {row.quantity}, requerido: {abs(delta)}"
        )
    row.avg_price_usd = next_avg(row.quantity, row.avg_price_usd, delta, cost).quantize(
        Decimal("0.000001")
    )
    row.quantity = row.quantity + delta
    row.save()
    return row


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
    description="",
    allow_negative=False,
):
    """Registra un movimiento y actualiza la foto de Stock de hoy (todo o nada)."""
    row, last = _stock_today(material, inventory_status)

    cost = unit_cost_usd(price, currency, exchange_rate)
    if price is None:
        price = row.avg_price_usd

    _apply_delta(material, inventory_status, quantity, cost, allow_negative)

    return InventoryMovements.objects.create(
        id_inventory_movement=movement_id,
        id_material=material,
        quantity=quantity,
        movement_type=movement_type,
        inventory_status=inventory_status,
        price=float(price),
        currency=currency,
        exchange_rate=exchange_rate,
        sale_order_line=sale_order_line,
        purchase_order_line=purchase_order_line,
        description=description,
        created_by=user,
    )


@transaction.atomic
def revert_movements(queryset):
    """Borra movimientos DEVOLVIENDO su efecto al Stock (nunca borrar movimientos a mano)."""
    n = 0
    for m in queryset.select_related("id_material", "inventory_status").order_by("-created_at"):
        _apply_delta(m.id_material, m.inventory_status, -m.quantity, None, allow_negative=True)
        m.delete()
        n += 1
    return n


@transaction.atomic
def revise_movement(movement, *, quantity=None, price=None, material=None, currency=None, exchange_rate=None):
    """Modifica un movimiento existente ajustando el Stock por la diferencia."""
    _apply_delta(movement.id_material, movement.inventory_status, -movement.quantity, None, allow_negative=True)

    if material is not None:
        movement.id_material = material
    if quantity is not None:
        movement.quantity = quantity
    if price is not None:
        movement.price = float(price)
    if currency is not None:
        movement.currency = currency
    if exchange_rate is not None:
        movement.exchange_rate = exchange_rate

    cost = unit_cost_usd(movement.price, movement.currency, movement.exchange_rate)
    _apply_delta(movement.id_material, movement.inventory_status, movement.quantity, cost)
    movement.save()
    return movement


@transaction.atomic
def rebuild_stock_from_movements():
    """
    Reconstruye TODA la tabla Stock a partir de InventoryMovements.

    El saldo inicial (31/12/2025) debe existir como movimientos STK_INI. Si todavía no los hay,
    se toma como base la foto de Stock <= 31/12/2025 para no perderla.
    """
    base_state, base_rows = {}, {}
    if not InventoryMovements.objects.filter(movement_type__symbol="STK_INI").exists():
        for s in Stock.objects.filter(date__lte=OPENING_DATE).order_by("date"):
            key = (s.id_material_id, s.inventory_status_id)
            base_state[key] = (s.quantity, s.avg_price_usd)
            base_rows[(key[0], key[1], s.date)] = (s.quantity, s.avg_price_usd)

    Stock.objects.all().delete()

    state, rows = dict(base_state), dict(base_rows)
    qs = InventoryMovements.objects.select_related("currency").order_by(
        "created_at", "id_inventory_movement"
    )
    for mv in qs.iterator():
        key = (mv.id_material_id, mv.inventory_status_id)
        q0, avg0 = state.get(key, (0, Decimal("0")))
        cost = unit_cost_usd(mv.price, mv.currency, mv.exchange_rate)
        avg1 = next_avg(q0, avg0, mv.quantity, cost)
        q1 = q0 + mv.quantity
        state[key] = (q1, avg1)
        d = timezone.localtime(mv.created_at).date()
        rows[(key[0], key[1], d)] = (q1, avg1)

    objs = []
    for (mat, st, d), (q, avg) in rows.items():
        avg = Decimal(avg).quantize(Decimal("0.000001"))
        objs.append(
            Stock(
                id_material_id=mat,
                inventory_status_id=st,
                date=d,
                quantity=q,
                avg_price_usd=avg,
                total_value_usd=(Decimal(q) * avg).quantize(Decimal("0.0001")),
            )
        )
    Stock.objects.bulk_create(objs, batch_size=500)
    return len(objs)


def unique_movement_id(base):
    """Devuelve `base`, o `base-2`, `base-3`... si ya existe (la PK es texto)."""
    if not InventoryMovements.objects.filter(pk=base).exists():
        return base
    n = 2
    while InventoryMovements.objects.filter(pk=f"{base}-{n}").exists():
        n += 1
    return f"{base}-{n}"
