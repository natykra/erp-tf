"""
Reconstruye TODO el inventario (movimientos + Stock) a partir de los documentos, pasando cada
unidad por las 5 instancias:  INCOMING -> ON_HAND -> OUTGOING/RESERVED -> DELIVERED.

    python manage.py reconstruir_inventario               # SIMULA: calcula y muestra, NO graba
    python manage.py reconstruir_inventario --yes         # graba
    python manage.py reconstruir_inventario --yes --sin-ventas-abiertas

Qué hace:
  1. seed_catalogos (tipos de movimiento / estados que usan las pantallas).
  2. Toma el saldo inicial al 31/12/2025 (movimientos STK_INI si ya existen; si no, la foto de Stock).
  3. Si no hay ventas abiertas, genera unas pocas de ejemplo (septiembre/octubre 2026) para que
     OUTGOING, RESERVED y un DELIVERED parcial tengan datos. (--sin-ventas-abiertas lo evita.)
  4. Recorre en orden cronológico: OC -> recepciones -> ventas -> despachos, generando exactamente los
     mismos movimientos que generan las pantallas.
  5. Borra movimientos y Stock anteriores y los reemplaza. Reconstruye Stock con el mismo servicio que
     usa el admin / rebuild_stock, y recalcula estados de OC y ventas.

NO toca: maestros, clientes, proveedores, usuarios, plan de cuentas, cobros/pagos, facturas.
Todo corre en UNA transacción: si algo falla no queda nada a medias.
"""
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.ids import get_next_id, line_id
from core.models import Currency
from customers.models import Customer
from inventory.models import InventoryMovements, InventoryStatus, MovementType, Stock
from inventory.services import OPENING_DATE, next_avg, rebuild_stock_from_movements, unit_cost_usd
from materials.models import Material
from purchases.models import (
    GoodReceipt, LinesGoodsReceipt, LinesPurchaseOrder, OrderStatus, PurchaseInvoice, PurchaseOrder,
)
from sales.models import (
    LinesSaleOrder, LinesSalesDelivery, SaleDelivery, SaleInvoice, SaleOrder, SaleSentStatus,
    SaleStatus, TaxCondition,
)

PH_PO, PH_GR, PH_SO, PH_SD = 0, 1, 2, 3
HOUR = {PH_PO: 8, PH_GR: 10, PH_SO: 12, PH_SD: 14}


def at(d, hour, micro=0):
    return timezone.make_aware(datetime.combine(d, time(hour, 0, 0, micro)))


class Sim:
    """Simula el inventario evento por evento y devuelve los movimientos a grabar."""

    def __init__(self):
        self.q = defaultdict(int)
        self.avg = defaultdict(lambda: Decimal("0"))
        self.moves = []
        self.errors = []
        self._seq = defaultdict(int)

    def mv(self, d, phase, mat, status, qty, price_usd, mtype, mid, so_line=None, po_line=None, user=None, desc=""):
        if qty == 0:
            return
        key = (mat, status)
        if qty < 0 and self.q[key] < -qty:
            self.errors.append(f"{mid}: {mat} {status} tiene {self.q[key]} y se piden {-qty} ({d})")
        cost = Decimal(price_usd) if price_usd else None
        self.avg[key] = next_avg(self.q[key], self.avg[key], qty, cost)
        self.q[key] += qty
        self._seq[d] += 1
        self.moves.append(
            dict(
                id=mid, mat=mat, status=status, qty=qty, mtype=mtype,
                price=float(cost if cost is not None else self.avg[key]),
                when=at(d, HOUR[phase], self._seq[d]),
                so_line=so_line, po_line=po_line, user=user, desc=desc,
            )
        )

    def wac(self, mat):
        return self.avg[(mat, "ON_HAND")] or self.avg[(mat, "INCOMING")] or Decimal("0")


class Command(BaseCommand):
    help = "Reconstruye movimientos y Stock (5 estados) desde los documentos, con saldo inicial al 31/12/2025."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Graba. Sin esto solo simula (rollback).")
        parser.add_argument("--sin-ventas-abiertas", action="store_true", help="No generar ventas abiertas de ejemplo.")
        parser.add_argument("--usuario", default=None, help="username para created_by (default: primer superusuario)")
        parser.add_argument("--seed", type=int, default=2026, help="semilla de las ventas de ejemplo")

    # ------------------------------------------------------------------ entrada
    def handle(self, *args, **o):
        self.o = o
        with transaction.atomic():
            call_command("seed_catalogos", verbosity=0)
            self.run()
            if not o["yes"]:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING("\nSIMULACIÓN: no se grabó nada. Repetí con --yes para aplicar."))
            else:
                self.stdout.write(self.style.SUCCESS("\nGrabado."))

    def log(self, m=""):
        self.stdout.write(m)

    # ------------------------------------------------------------------ lógica
    def run(self):
        U = get_user_model()
        self.user = (
            U.objects.get(username=self.o["usuario"]) if self.o["usuario"]
            else U.objects.filter(is_superuser=True).order_by("pk").first()
        )
        self.usd = Currency.objects.get(symbol="USD")
        self.st = {s.code: s for s in InventoryStatus.objects.all()}
        self.mt = {m.symbol: m for m in MovementType.objects.all()}

        opening = self.get_opening()
        self.log(f"Saldo inicial {OPENING_DATE}: {len(opening)} materiales, {sum(q for q, _ in opening.values())} unidades")

        sim = self.simulate(opening)
        if sim.errors:
            self.fail(sim)

        if not self.o["sin_ventas_abiertas"] and not self.has_open_sales():
            n = self.generate_open_sales(sim)
            self.log(f"Ventas abiertas de ejemplo generadas: {n}")
            sim = self.simulate(opening)
            if sim.errors:
                self.fail(sim)

        self.persist(sim, opening)
        self.fix_document_fields()
        self.fix_statuses()
        self.report()

    def fail(self, sim):
        self.log(self.style.ERROR(f"{len(sim.errors)} inconsistencias (nada se graba):"))
        for e in sim.errors[:40]:
            self.log("  - " + e)
        raise CommandError("La simulación encontró stock negativo; revisá los documentos listados.")

    def get_opening(self):
        ini = InventoryMovements.objects.filter(movement_type__symbol="STK_INI", inventory_status__code="ON_HAND")
        opening = {}
        if ini.exists():
            for m in ini:
                q0, p0 = opening.get(m.id_material_id, (0, Decimal("0")))
                opening[m.id_material_id] = (q0 + m.quantity, Decimal(str(m.price)))
            return opening
        for s in Stock.objects.filter(date=OPENING_DATE, inventory_status__code="ON_HAND"):
            if s.quantity:
                opening[s.id_material_id] = (s.quantity, Decimal(s.avg_price_usd))
        if not opening:
            raise CommandError(f"No hay saldo inicial al {OPENING_DATE} (ni movimientos STK_INI ni Stock a esa fecha).")
        return opening

    def has_open_sales(self):
        return any(l.quantity > l.sent_quantity for l in LinesSaleOrder.objects.only("quantity", "sent_quantity"))

    # ------------------------------------------------------------------ simulación
    def simulate(self, opening):
        sim = Sim()
        u = self.user
        for mat, (q, avg) in sorted(opening.items()):
            sim.mv(OPENING_DATE, PH_GR, mat, "ON_HAND", q, avg, "STK_INI", f"STK-INI-{mat}", user=u, desc="Saldo inicial 31/12/2025")

        events = []
        for l in LinesPurchaseOrder.objects.select_related("id_purchase_order", "currency_supplier").order_by(
            "id_purchase_order__issue_date", "id_purchase_order_id", "position", "pk"
        ):
            events.append((l.id_purchase_order.issue_date, PH_PO, "po", l))

        gr_i = defaultdict(int)
        for l in LinesGoodsReceipt.objects.select_related(
            "id_goods_receipt", "id_purchase_order_line__id_purchase_order", "id_purchase_order_line__currency_supplier"
        ).order_by("id_goods_receipt__receipt_date", "id_goods_receipt__id_goods_receipt", "pk"):
            gr_i[l.id_goods_receipt_id] += 1
            l.i = gr_i[l.id_goods_receipt_id]
            events.append((l.id_goods_receipt.receipt_date, PH_GR, "gr", l))

        for l in LinesSaleOrder.objects.select_related("id_sale_order").order_by(
            "id_sale_order__issue_date", "id_sale_order__id_sale_order", "position", "pk"
        ):
            events.append((l.id_sale_order.issue_date, PH_SO, "so", l))

        sd_i = defaultdict(int)
        for l in LinesSalesDelivery.objects.select_related("id_sales_delivery", "id_sales_order_line__id_sale_order").order_by(
            "id_sales_delivery__delivery_date", "id_sales_delivery__id_sales_delivery", "pk"
        ):
            sd_i[l.id_sales_delivery_id] += 1
            l.i = sd_i[l.id_sales_delivery_id]
            events.append((l.id_sales_delivery.delivery_date, PH_SD, "sd", l))

        events.sort(key=lambda e: (e[0], e[1]))

        self.cost_mismatch = 0
        for d, phase, kind, l in events:
            getattr(self, "ev_" + kind)(sim, d, l, u)
        return sim

    def ev_po(self, sim, d, l, u):
        po = l.id_purchase_order
        p = unit_cost_usd(l.price, l.currency_supplier, po.exchange_rate)
        sim.mv(d, PH_PO, l.id_material_id, "INCOMING", l.quantity, p, "INC",
               f"INC-{po.id_purchase_order}-{l.position}", po_line=l, user=u)

    def ev_gr(self, sim, d, l, u):
        pol = l.id_purchase_order_line
        po = pol.id_purchase_order
        m = pol.id_material_id
        p = unit_cost_usd(pol.price, pol.currency_supplier, po.exchange_rate)
        ref = f"GR-{l.id_goods_receipt.id_goods_receipt}-{l.i}"
        r = l.received_quantity
        reserved = max(0, sim.q[(m, "RESERVED")])
        x = min(r, reserved)
        if r - x > 0:
            sim.mv(d, PH_GR, m, "ON_HAND", r - x, p, "COM", f"{ref}-S", po_line=pol, user=u)
        if x > 0:
            sim.mv(d, PH_GR, m, "RESERVED", -x, p, "COM", f"{ref}-R-CLR", po_line=pol, user=u)
            sim.mv(d, PH_GR, m, "OUTGOING", x, p, "COM", f"{ref}-R-SET", po_line=pol, user=u)
        sim.mv(d, PH_GR, m, "INCOMING", -r, p, "ADJ+", f"ADJ-{l.id_goods_receipt.id_goods_receipt}-{l.i}", po_line=pol, user=u)

    def ev_so(self, sim, d, l, u):
        so = l.id_sale_order.id_sale_order
        m = l.id_material_id
        cost = l.cost_usd or sim.wac(m)
        if abs(Decimal(l.cost_usd or 0) - sim.wac(m)) > Decimal("0.0001") and l.cost_usd:
            self.cost_mismatch += 1
        from_stock = min(l.quantity, max(0, sim.q[(m, "ON_HAND")]))
        to_res = l.quantity - from_stock
        if from_stock > 0:
            sim.mv(d, PH_SO, m, "ON_HAND", -from_stock, cost, "VTA", f"VTA-OH-{so}-{l.position}", so_line=l, user=u)
            sim.mv(d, PH_SO, m, "OUTGOING", from_stock, cost, "VTA", f"VTA-OUT-{so}-{l.position}", so_line=l, user=u)
        if to_res > 0:
            sim.mv(d, PH_SO, m, "RESERVED", to_res, cost, "VTA", f"VTA-RES-{so}-{l.position}", so_line=l, user=u)

    def ev_sd(self, sim, d, l, u):
        sol = l.id_sales_order_line
        m = sol.id_material_id
        cost = sol.cost_usd or sim.wac(m)
        sd = l.id_sales_delivery.id_sales_delivery
        sim.mv(d, PH_SD, m, "OUTGOING", -l.sent_quantity, cost, "VTA", f"DSP-CLR-{sd}-{l.i}", so_line=sol, user=u)
        sim.mv(d, PH_SD, m, "DELIVERED", l.sent_quantity, cost, "ADJ-", f"ADJ-DEL-{sd}-{l.i}", so_line=sol, user=u)

    # ------------------------------------------------------------------ ventas abiertas de ejemplo
    def generate_open_sales(self, sim):
        rng = random.Random(self.o["seed"])
        onhand = {m: q for (m, s), q in sim.q.items() if s == "ON_HAND" and q > 0}
        incoming = {m: q for (m, s), q in sim.q.items() if s == "INCOMING" and q > 0}
        customers = list(Customer.objects.select_related("currency", "seller").order_by("pk"))
        tax = TaxCondition.objects.order_by("pk").first()
        last_fx = SaleOrder.objects.order_by("-issue_date", "-pk").values_list("exchange_rate", flat=True).first() or Decimal("1")
        sent_status = SaleSentStatus.objects.get(symbol="ENVIADO")
        sale_status = SaleStatus.objects.get(symbol="CONFIRMADO")

        price_hist = {}
        for l in LinesSaleOrder.objects.order_by("pk"):
            price_hist[(l.id_material_id, l.currency_id)] = l.price

        remaining = dict(onhand)
        big = sorted([m for m, q in remaining.items() if q >= 60])
        rng.shuffle(big)
        used = set()

        def pick_qty(m, lo, hi):
            q = int(remaining[m] * rng.uniform(lo, hi))
            q = max(5, (q // 5) * 5)
            return min(q, remaining[m])

        def take(n):
            out = []
            for m in big:
                if m not in used and remaining.get(m, 0) >= 30:
                    out.append(m)
                    used.add(m)
                if len(out) == n:
                    break
            return out

        specs = []  # (fecha, [(mat, qty)], entrega_parcial_fecha|None, fracción|None)
        # A) con stock, sin despachar -> OUTGOING
        for i in range(7):
            ms = take(rng.choice([1, 2, 2, 3]))
            if not ms:
                break
            lines = []
            for m in ms:
                q = pick_qty(m, 0.08, 0.3)
                remaining[m] -= q
                lines.append((m, q))
            specs.append((date(2026, 9, 28) + timedelta(days=i % 5), lines, None, None))
        # B) despacho parcial -> OUTGOING + DELIVERED
        for i in range(4):
            ms = take(rng.choice([1, 2]))
            if not ms:
                break
            lines = []
            for m in ms:
                q = pick_qty(m, 0.1, 0.25)
                remaining[m] -= q
                lines.append((m, q))
            d0 = date(2026, 9, 29) + timedelta(days=i)
            specs.append((d0, lines, d0 + timedelta(days=2), rng.uniform(0.4, 0.6)))
        # D) despacho total sin facturar -> DELIVERED
        for i in range(2):
            ms = take(1)
            if not ms:
                break
            m = ms[0]
            q = pick_qty(m, 0.05, 0.15)
            remaining[m] -= q
            d0 = date(2026, 9, 30) + timedelta(days=i)
            specs.append((d0, [(m, q)], d0 + timedelta(days=1), 1.0))
        # C) más de lo que hay en estantería, con OC en camino -> RESERVED
        cands = sorted((m for m in incoming if remaining.get(m, 0) <= 400), key=lambda m: -incoming[m])
        n_c = 0
        for m in cands:
            if n_c == 5:
                break
            res = max(5, (int(incoming[m] * rng.uniform(0.15, 0.4)) // 5) * 5)
            res = min(res, incoming[m])
            q = remaining.get(m, 0) + res
            remaining[m] = 0
            specs.append((date(2026, 10, 5) + timedelta(days=n_c % 4), [(m, q)], None, None))
            n_c += 1

        # ---- crear documentos
        specs.sort(key=lambda s: s[0])
        created = 0
        for d0, lines, d_del, frac in specs:
            cust = rng.choice(customers)
            so_id = get_next_id(SaleOrder, "id_sale_order", "VTA-")
            so = SaleOrder.objects.create(
                id_sale_order=so_id, id_customer=cust, id_seller=cust.seller, exchange_rate=last_fx,
                status=sale_status, delivery_date=d0 + timedelta(days=7), created_by=self.user,
            )
            SaleOrder.objects.filter(pk=so.pk).update(issue_date=d0, created_at=at(d0, HOUR[PH_SO]))
            sol_list = []
            for pos, (m, q) in enumerate(lines, start=1):
                cur = cust.currency
                cost = sim.wac(m)
                if (m, cur.pk) in price_hist:
                    price = price_hist[(m, cur.pk)]
                else:
                    price = (cost * Decimal("1.4")) * (1 if cur.symbol == "USD" else Decimal(last_fx))
                sol = LinesSaleOrder.objects.create(
                    id_sale_order_line=line_id(so_id, pos), id_sale_order=so, id_material_id=m, position=pos,
                    quantity=q, price=Decimal(price).quantize(Decimal("0.0001")), currency=cur, tax_condition=tax,
                    cost_usd=cost.quantize(Decimal("0.000001")), created_by=self.user,
                )
                LinesSaleOrder.objects.filter(pk=sol.pk).update(created_at=at(d0, HOUR[PH_SO]))
                sol_list.append(sol)
            if d_del:
                sd_id = get_next_id(SaleDelivery, "id_sales_delivery", "REM-")
                sd = SaleDelivery.objects.create(
                    id_sales_delivery=sd_id, id_sale_order=so, delivery_date=d_del, status=sent_status, created_by=self.user
                )
                SaleDelivery.objects.filter(pk=sd.pk).update(created_at=at(d_del, HOUR[PH_SD]))
                for pos, sol in enumerate(sol_list, start=1):
                    sent = sol.quantity if frac >= 1 else max(1, min(sol.quantity - 1, int(sol.quantity * frac)))
                    lsd = LinesSalesDelivery.objects.create(
                        id_sales_delivery_line=line_id(sd_id, pos), id_sales_delivery=sd, id_sales_order_line=sol,
                        id_material=sol.id_material, sent_quantity=sent, created_by=self.user,
                    )
                    LinesSalesDelivery.objects.filter(pk=lsd.pk).update(created_at=at(d_del, HOUR[PH_SD]))
                    sol.sent_quantity = sent
                    sol.save(update_fields=["sent_quantity"])
            created += 1
        return created

    # ------------------------------------------------------------------ grabar
    def persist(self, sim, opening):
        InventoryMovements.objects.all().delete()
        Stock.objects.all().delete()

        objs = []
        for m in sim.moves:
            objs.append(
                InventoryMovements(
                    id_inventory_movement=m["id"], id_material_id=m["mat"], quantity=m["qty"], price=m["price"],
                    currency=self.usd, exchange_rate=Decimal("1"), movement_type=self.mt[m["mtype"]],
                    inventory_status=self.st[m["status"]], sale_order_line=m["so_line"], purchase_order_line=m["po_line"],
                    description=m["desc"], created_by=m["user"],
                )
            )
        InventoryMovements.objects.bulk_create(objs, batch_size=300)
        by_id = {o.id_inventory_movement: o for o in objs}
        for m in sim.moves:
            o = by_id[m["id"]]
            o.created_at = o.updated_at = m["when"]
        InventoryMovements.objects.bulk_update(objs, ["created_at", "updated_at"], batch_size=300)

        n = rebuild_stock_from_movements()
        self.log(f"Movimientos: {len(objs)} | fotos de Stock: {n}")
        self.sim = sim

    def fix_document_fields(self):
        # cantidades de las líneas = suma de sus recepciones / despachos
        changed = 0
        rec = defaultdict(int)
        for l in LinesGoodsReceipt.objects.all():
            rec[l.id_purchase_order_line_id] += l.received_quantity
        for l in LinesPurchaseOrder.objects.all():
            l.received_quantity = rec.get(l.pk, 0)
            l.inventory_movement_ref = f"INC-{l.id_purchase_order_id}-{l.position}"
            l.save(update_fields=["received_quantity", "inventory_movement_ref"])
        sent = defaultdict(int)
        for l in LinesSalesDelivery.objects.all():
            sent[l.id_sales_order_line_id] += l.sent_quantity
        first_mv = {}
        for mv in InventoryMovements.objects.filter(sale_order_line__isnull=False).order_by("created_at"):
            first_mv.setdefault(mv.sale_order_line_id, mv.id_inventory_movement)
        for l in LinesSaleOrder.objects.all():
            if l.sent_quantity != sent.get(l.pk, 0):
                changed += 1
            l.sent_quantity = sent.get(l.pk, 0)
            l.inventory_movement_ref = first_mv.get(l.pk, "")
            l.save(update_fields=["sent_quantity", "inventory_movement_ref"])
        gr_i = defaultdict(int)
        for l in LinesGoodsReceipt.objects.order_by("id_goods_receipt__receipt_date", "id_goods_receipt__id_goods_receipt", "pk"):
            gr_i[l.id_goods_receipt_id] += 1
            l.inventory_movement_ref = f"GR-{l.id_goods_receipt.id_goods_receipt}-{gr_i[l.id_goods_receipt_id]}"
            l.save(update_fields=["inventory_movement_ref"])
        sd_i = defaultdict(int)
        for l in LinesSalesDelivery.objects.order_by("id_sales_delivery__delivery_date", "id_sales_delivery__id_sales_delivery", "pk"):
            sd_i[l.id_sales_delivery_id] += 1
            l.inventory_movement_ref = f"DSP-CLR-{l.id_sales_delivery.id_sales_delivery}-{sd_i[l.id_sales_delivery_id]}"
            l.save(update_fields=["inventory_movement_ref"])
        if changed:
            self.log(f"  (sent_quantity corregido en {changed} líneas de venta)")

    def fix_statuses(self):
        from purchases.models import OrderStatus as OS
        os_ = {s.symbol: s for s in OS.objects.all()}
        invoiced_po = set(PurchaseInvoice.objects.values_list("id_purchase_order_id", flat=True))
        forced = set(
            InventoryMovements.objects.filter(id_inventory_movement__startswith="CLS-").values_list(
                "purchase_order_line__id_purchase_order_id", flat=True
            )
        )
        for po in PurchaseOrder.objects.all():
            lines = list(po.linespurchaseorder_set.all())
            total, rec = sum(l.quantity for l in lines), sum(l.received_quantity for l in lines)
            inv = po.pk in invoiced_po
            if po.pk in forced:
                sym = "CERRADO"
            elif rec >= total:
                sym = "CERRADO" if inv else "RECIBIDO"
            elif rec > 0:
                sym = "IMPUTADO" if inv else "PARCIALMENTE_RECIBIDO"
            else:
                sym = "IMPUTADO" if inv else "CONFIRMADO"
            if po.status_id != os_[sym].pk:
                po.status = os_[sym]
                po.save(update_fields=["status"])

        ss = {s.symbol: s for s in SaleStatus.objects.all()}
        invoiced_so = set(SaleInvoice.objects.values_list("id_sale_order_id", flat=True))
        for so in SaleOrder.objects.all():
            lines = list(so.lines.all())
            total, sent = sum(l.quantity for l in lines), sum(l.sent_quantity for l in lines)
            inv = so.pk in invoiced_so
            if sent >= total:
                sym = "CERRADO" if inv else "ENVIADO"
            elif sent > 0:
                sym = "IMPUTADO" if inv else "PARCIALMENTE_ENVIADO"
            else:
                sym = "IMPUTADO" if inv else "CONFIRMADO"
            if so.status_id != ss[sym].pk:
                so.status = ss[sym]
                so.save(update_fields=["status"])

    # ------------------------------------------------------------------ reporte
    def report(self):
        self.log("\nSTOCK ACTUAL por estado (último saldo de cada material)")
        self.log(f"{'estado':<11}{'materiales':>11}{'unidades':>12}{'valor USD':>14}")
        for code in ("ON_HAND", "INCOMING", "RESERVED", "OUTGOING", "DELIVERED"):
            qty = val = n = 0
            seen = set()
            for s in Stock.objects.filter(inventory_status__code=code).order_by("id_material_id", "-date"):
                if s.id_material_id in seen:
                    continue
                seen.add(s.id_material_id)
                if s.quantity:
                    n += 1
                    qty += s.quantity
                    val += float(s.total_value_usd)
            self.log(f"{code:<11}{n:>11}{qty:>12,}{val:>14,.0f}")
        if self.cost_mismatch:
            self.log(f"\nAviso: {self.cost_mismatch} líneas de venta tienen cost_usd distinto del PMP recalculado (se respetó el cost_usd guardado).")
