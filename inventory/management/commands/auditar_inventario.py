"""
Auditoría de inventario. Solo LEE; no modifica nada.

    python manage.py auditar_inventario

Controles:
  1. Stock (último saldo) == suma de movimientos, por material y estado.
  2. Ningún saldo negativo.
  3. INCOMING   == Σ(cantidad - recibido) de las líneas de OC (menos cierres forzados).
  4. DELIVERED  == Σ enviado de las líneas de venta.
  5. OUTGOING + RESERVED == Σ(cantidad - enviado) de las líneas de venta.
  6. Conservación física por material:  ON_HAND + OUTGOING == saldo inicial + recibido - enviado (+ ajustes manuales).
  7. Líneas de OC: recibido == Σ recepciones;  líneas de venta: enviado == Σ despachos.
  8. Estados de OC / venta coherentes con las cantidades.
  9. Todo movimiento de OC/recepción/venta/despacho está enlazado a su línea.
Sale con código 1 si algún control falla.
"""
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db.models import Sum
from django.utils import timezone

from inventory.models import InventoryMovements, Stock
from purchases.models import LinesGoodsReceipt, LinesPurchaseOrder, PurchaseOrder
from sales.models import LinesSaleOrder, LinesSalesDelivery, SaleOrder

MANUAL = ("PERDIDA", "USO_INT", "COM_DEV", "STK_INI")


class Command(BaseCommand):
    help = "Audita la consistencia de Stock, movimientos y documentos (solo lectura)."

    def handle(self, *args, **opts):
        self.fails = 0
        self.checks = 0

        latest = {}
        for s in Stock.objects.select_related("inventory_status").order_by("date", "pk"):
            latest[(s.id_material_id, s.inventory_status.code)] = s.quantity

        mov = defaultdict(int)
        for m in InventoryMovements.objects.select_related("inventory_status").only(
            "id_material", "inventory_status", "quantity"
        ):
            mov[(m.id_material_id, m.inventory_status.code)] += m.quantity

        # 1 -------------------------------------------------------------
        bad = [(k, latest.get(k, 0), mov.get(k, 0)) for k in set(latest) | set(mov) if latest.get(k, 0) != mov.get(k, 0)]
        self.control("1. Stock == suma de movimientos (material, estado)", bad)

        # 1b ------------------------------------------------------------
        daily = defaultdict(int)
        for m in InventoryMovements.objects.select_related("inventory_status").only(
            "id_material", "inventory_status", "quantity", "created_at"
        ):
            daily[(m.id_material_id, m.inventory_status.code, timezone.localtime(m.created_at).date())] += m.quantity
        running, expected_rows = defaultdict(int), {}
        for (mat, code, d) in sorted(daily, key=lambda k: (k[0], k[1], k[2])):
            running[(mat, code)] += daily[(mat, code, d)]
            expected_rows[(mat, code, d)] = running[(mat, code)]
        bad = []
        for s_ in Stock.objects.select_related("inventory_status"):
            k = (s_.id_material_id, s_.inventory_status.code, s_.date)
            if k in expected_rows and expected_rows[k] != s_.quantity:
                bad.append((k, s_.quantity, expected_rows[k]))
        missing = [k for k in expected_rows if not Stock.objects.filter(id_material_id=k[0], inventory_status__code=k[1], date=k[2]).exists()] if not bad else []
        self.control("1b. Cada foto histórica de Stock == acumulado de movimientos a esa fecha", bad + missing[:5])

        # 2 -------------------------------------------------------------
        neg = list(Stock.objects.filter(quantity__lt=0).values_list("id_material_id", "inventory_status__code", "date", "quantity")[:20])
        self.control("2. Sin saldos negativos", neg)

        def total(code):
            return sum(q for (m, c), q in latest.items() if c == code)

        # 3 -------------------------------------------------------------
        agg = LinesPurchaseOrder.objects.aggregate(q=Sum("quantity"), r=Sum("received_quantity"))
        forced = -(InventoryMovements.objects.filter(id_inventory_movement__startswith="CLS-").aggregate(s=Sum("quantity"))["s"] or 0)
        expected = (agg["q"] or 0) - (agg["r"] or 0) - forced
        self.control(f"3. INCOMING ({total('INCOMING'):,}) == pendiente de recibir en OC ({expected:,})",
                   [] if total("INCOMING") == expected else [("INCOMING", total("INCOMING"), expected)])

        # 4 / 5 ---------------------------------------------------------
        agg = LinesSaleOrder.objects.aggregate(q=Sum("quantity"), s=Sum("sent_quantity"))
        sent, pending = agg["s"] or 0, (agg["q"] or 0) - (agg["s"] or 0)
        self.control(f"4. DELIVERED ({total('DELIVERED'):,}) == enviado en ventas ({sent:,})",
                   [] if total("DELIVERED") == sent else [("DELIVERED", total("DELIVERED"), sent)])
        got = total("OUTGOING") + total("RESERVED")
        self.control(f"5. OUTGOING + RESERVED ({got:,}) == pendiente de enviar en ventas ({pending:,})",
                   [] if got == pending else [("OUT+RES", got, pending)])

        # 6 -------------------------------------------------------------
        rec = defaultdict(int)
        for l in LinesGoodsReceipt.objects.all():
            rec[l.id_material_id] += l.received_quantity
        snt = defaultdict(int)
        for l in LinesSalesDelivery.objects.all():
            snt[l.id_material_id] += l.sent_quantity
        manual = defaultdict(int)
        for m in InventoryMovements.objects.filter(inventory_status__code="ON_HAND", movement_type__symbol__in=MANUAL):
            manual[m.id_material_id] += m.quantity
        mats = {m for m, _ in latest} | set(rec) | set(snt)
        bad = []
        for m in sorted(mats):
            physical = latest.get((m, "ON_HAND"), 0) + latest.get((m, "OUTGOING"), 0)
            exp = manual[m] + rec[m] - snt[m]
            if physical != exp:
                bad.append((m, physical, exp))
        self.control("6. Conservación física: ON_HAND + OUTGOING == inicial + recibido - enviado", bad)

        # 7 -------------------------------------------------------------
        bad = []
        recs = defaultdict(int)
        for l in LinesGoodsReceipt.objects.all():
            recs[l.id_purchase_order_line_id] += l.received_quantity
        for l in LinesPurchaseOrder.objects.all():
            if l.received_quantity != recs.get(l.pk, 0) or l.received_quantity > l.quantity:
                bad.append(("OC", l.id_purchase_order_line, l.received_quantity, recs.get(l.pk, 0)))
        sents = defaultdict(int)
        for l in LinesSalesDelivery.objects.all():
            sents[l.id_sales_order_line_id] += l.sent_quantity
        for l in LinesSaleOrder.objects.all():
            if l.sent_quantity != sents.get(l.pk, 0) or l.sent_quantity > l.quantity:
                bad.append(("VTA", l.id_sale_order_line, l.sent_quantity, sents.get(l.pk, 0)))
        self.control("7. Líneas: recibido/enviado == suma de recepciones/despachos y <= cantidad", bad)

        # 8 -------------------------------------------------------------
        bad = []
        for po in PurchaseOrder.objects.select_related("status"):
            ls = list(po.linespurchaseorder_set.all())
            t, r = sum(l.quantity for l in ls), sum(l.received_quantity for l in ls)
            sym = po.status.symbol
            if (r == 0 and sym in ("RECIBIDO", "PARCIALMENTE_RECIBIDO")) or (r >= t and sym in ("CONFIRMADO", "PARCIALMENTE_RECIBIDO")):
                bad.append((po.pk, sym, t, r))
        for so in SaleOrder.objects.select_related("status"):
            ls = list(so.lines.all())
            t, s = sum(l.quantity for l in ls), sum(l.sent_quantity for l in ls)
            sym = so.status.symbol
            if (s == 0 and sym in ("ENVIADO", "PARCIALMENTE_ENVIADO")) or (s >= t and sym in ("CONFIRMADO", "PARCIALMENTE_ENVIADO")):
                bad.append((so.pk, sym, t, s))
        self.control("8. Estados de OC y ventas coherentes con cantidades", bad)

        # 9 -------------------------------------------------------------
        orphans = list(
            InventoryMovements.objects.filter(sale_order_line__isnull=True, purchase_order_line__isnull=True)
            .exclude(movement_type__symbol__in=MANUAL)
            .values_list("id_inventory_movement", flat=True)[:20]
        )
        self.control("9. Todo movimiento de documento está enlazado a su línea", orphans)

        # resumen ------------------------------------------------------
        self.stdout.write("\nSaldo actual:")
        for code in ("ON_HAND", "INCOMING", "RESERVED", "OUTGOING", "DELIVERED"):
            self.stdout.write(f"  {code:<10}{total(code):>12,}")
        if self.fails:
            self.stdout.write(self.style.ERROR(f"\n{self.fails} de {self.checks} controles FALLARON"))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS(f"\nTODO OK ({self.checks} controles)"))

    def control(self, title, problems):
        self.checks += 1
        if problems:
            self.fails += 1
            self.stdout.write(self.style.ERROR(f"FALLA  {title}  [{len(problems)}]"))
            for p in problems[:8]:
                self.stdout.write(f"         {p}")
        else:
            self.stdout.write(self.style.SUCCESS(f"OK     {title}"))
