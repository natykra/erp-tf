import json
import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import IntegerField, Max, Sum
from django.db.models.functions import Cast
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from decimal import Decimal, InvalidOperation

from .models import(
    OrderStatus, PurchaseOrder, LinesPurchaseOrder,
    GoodReceipt, GoodReceiptStatus, LinesGoodsReceipt,
    PurchaseInvoice, LinesPurchaseInvoice
)

from suppliers.models import Supplier
from materials.models import Material, Linea
from core.models import Currency, Country
from users.models import UserRole
from inventory.models import MovementType, InventoryMovements, InventoryStatus, Stock
from inventory.services import apply_inventory_movement
from accounting.models import AccountAccount, Journal

@login_required
def purchase_order_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__purchases'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('dashboard')

    purchase_orders_list = PurchaseOrder.objects.select_related('id_supplier', 'created_by').all()

    id_purchase_order = request.GET.get('id_purchase_order')
    supplier_id = request.GET.get('id_supplier__id_supplier')
    country = request.GET.get('country')
    status_symbol = request.GET.get('status__symbol')

    if id_purchase_order:
        purchase_orders_list = purchase_orders_list.filter(id_purchase_order__icontains=id_purchase_order)
    if supplier_id:
        purchase_orders_list = purchase_orders_list.filter(id_supplier__id_supplier__icontains=supplier_id)
    if country:
        purchase_orders_list = purchase_orders_list.filter(id_supplier__country__name__iexact=country)
    if status_symbol:
        try:
            purchase_orders_list = purchase_orders_list.filter(status__symbol__iexact=status_symbol)
        except OrderStatus.DoesNotExist:
            purchase_orders_list = purchase_orders_list.none()

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="purchase_orders.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID PO', 'Supplier ID', 'Supplier Name','Country','Delivery Date', 'Issue Date','Created By', 'Created At'])

        for po in purchase_orders_list:
            writer.writerow([
                po.id_purchase_order,
                po.id_supplier.id_supplier,
                po.id_supplier.name,
                po.id_supplier.country,
                po.delivery_date,
                po.issue_date.strftime('%Y-%m-%d'),
                po.status.symbol,
                po.status.name,
                po.created_by.username if po.created_by else 'N/A',
                po.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response

    paginator = Paginator(purchase_orders_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    try:
        all_country = Country.objects.all().order_by('name')
    except NameError:
        all_country = []

    all_statuses_po = OrderStatus.objects.all().order_by('symbol')

    context = {
        'page_obj': page_obj,
        'all_country': all_country,
        'all_statuses_po': all_statuses_po,
        'permissions': {'purchase_orders': max_permission}
    }

    return render(request, 'purchases/purchase_order_list.html', context)

def get_supplier_details(request,supplier_id):

    supplier = get_object_or_404(Supplier, id_supplier=supplier_id)

    data = {
        'id_supplier': supplier.id_supplier,
        'name': supplier.name,
        'legal_name': supplier.legal_name,
        'country': supplier.country.name,
        'currency': supplier.currency.symbol,
    }

    return JsonResponse(data)

def get_material_details(request,material_id):

    material = get_object_or_404(Material, id_material=material_id)

    data = {
        'id_material': material.id_material,
        'linea': material.linea.symbol,
        'name': material.name,
            }

    return JsonResponse(data)

def get_materials_by_linea(request):

    linea_id = request.GET.get('linea_id')
    materials = Material.objects.filter(linea_id=linea_id, status__name='Activo')
    data = [{'id': m.pk, 'name': m.name} for m in materials]
    return JsonResponse(data, safe=False)

def get_next_id(model_class, field_name):
    result = model_class.objects.annotate(
        id_int = Cast(field_name, IntegerField())
    ).aggregate(max_val=Max('id_int'))

    last_id = result.get('max_val')
    next_number = (last_id + 1) if last_id is not None else 1
    return str(next_number).zfill(10)

@login_required
def purchase_order_form(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__purchases'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('purchases/purchase_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    all_supplier = Supplier.objects.all().order_by('name')
    all_lineas = Linea.objects.all()
    all_materials = Material.objects.all()

    context = {
        'is_detail': False,
        'title': 'Create New Purchase Order',
        'all_supplier': all_supplier,
        'all_lineas': all_lineas,
        'all_materials': all_materials,
    }

    return render(request, 'purchases/purchase_order_form.html', context)

@login_required
def purchase_order_detail(request,po_pk):

    purchase_order = get_object_or_404(
        PurchaseOrder.objects.select_related('id_supplier', 'status').prefetch_related('linespurchaseorder_set__id_material'),
        id_purchase_order=po_pk
    )

    order_lines = purchase_order.linespurchaseorder_set.all().order_by('position')

    all_supplier = Supplier.objects.all().order_by('name')

    context = {
        'purchase_order': purchase_order,
        'order_lines': order_lines,
        'all_supplier': all_supplier,
        'is_detail': True,
        'is_edit': False,
        'goods_receipt_url_name': 'purchases:goods_receipt_create',
        'invoice_url_name': 'purchases:invoice_create',
    }

    return render(request, 'purchases/purchase_order_form.html', context)

@login_required
def purchase_order_edit(request,po_pk):

    purchase_order = get_object_or_404(
        PurchaseOrder.objects.select_related('id_supplier', 'status').prefetch_related('linespurchaseorder_set__id_material'),
        id_purchase_order=po_pk
    )

    order_lines = purchase_order.linespurchaseorder_set.all().order_by('position')

    all_supplier = Supplier.objects.all().order_by('name')
    all_lineas = Linea.objects.all()
    all_materials = Material.objects.all()

    context = {
        'purchase_order': purchase_order,
        'order_lines': order_lines,
        'is_detail': False,
        'is_edit': True,
        'all_supplier': all_supplier,
        'all_lineas': all_lineas,
        'all_materials': all_materials,
        'goods_receipt_url_name': 'purchases:goods_receipt_edit',
        'invoice_url_name': 'purchases:invoice_edit',
    }

    return render(request, 'purchases/purchase_order_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
def save_purchase_order(request):

    try:
        data = json.loads(request.body)

        po_pk = data.get('purchase_order_pk')
        supplier_id_str = data.get('id_supplier')
        delivery_date_str = data.get('delivery_date')
        rate = data.get('exchange_rate')
        lines_data = data.get('lines',[])

        if not supplier_id_str or not lines_data:
            return JsonResponse({'Error ':'Faltan campos obligatorios (Proveedor, Fecha de Recepcion o Productos)'}, status=400)

        supplier = get_object_or_404(Supplier, id_supplier=supplier_id_str)
        status = get_object_or_404(OrderStatus,symbol='CONFIRMADO')

        if isinstance(rate, str):
            rate = rate.replace(',', '.')

        exchange_rate_val = Decimal(rate) if rate else Decimal('1.0000')

        if po_pk:
            purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)

            if LinesGoodsReceipt.objects.filter(
                id_purchase_order_line__id_purchase_order=purchase_order
            ).exists():
                raise ValueError(
                "La Orden de Compra ya posee una Recepción. No puede ser modificada."
            )

            purchase_order.id_supplier = supplier
            purchase_order.delivery_date = delivery_date_str
            purchase_order.exchange_rate = exchange_rate_val

            purchase_order.save()
            #purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)
            #purchase_order.id_supplier = supplier
            #purchase_order.delivery_date = delivery_date_str
            #purchase_order.exchange_rate = exchange_rate_val
            #purchase_order.status = status
            #purchase_order.save()
            next_po_id = purchase_order.id_purchase_order

            #LinesPurchaseOrder.objects.filter(id_purchase_order=purchase_order).delete()
            #InventoryMovements.objects.filter(id_inventory_movement__icontains=next_po_id).delete()
            #if LinesGoodsReceipt.objects.filter(
            #    id_purchase_order_line__id_purchase_order=purchase_order
            #).exists():
            #    raise ValueError(
            #    "La Orden de Compra ya posee una Recepción. No puede ser modificada."
            #)

        else:
            if not lines_data:
                return JsonResponse({'Error': 'La orden debe tener al menos una línea'}, status=400)

            next_po_id = get_next_id(PurchaseOrder, 'id_purchase_order')

            purchase_order = PurchaseOrder.objects.create(
                id_purchase_order = next_po_id,
                id_supplier = supplier,
                exchange_rate=exchange_rate_val,
                delivery_date = delivery_date_str,
                status = status,
                created_by = request.user,
            )

        status_incoming = get_object_or_404(InventoryStatus, code = 'INCOMING')
        movement_type_inc = get_object_or_404(MovementType, symbol ="INC")

        #positions_received = {
        #    line.get("position")
        #    for line in lines_data
        #}

        line_pks = {
           line.get("line_pk")
            for line in lines_data
            if line.get("line_pk")
        }

        InventoryMovements.objects.filter(
            purchase_order_line__id_purchase_order=purchase_order
        ).exclude(
            purchase_order_line__pk__in=line_pks
            #purchase_order_line__position__in=positions_received
        ).delete()

        purchase_order.linespurchaseorder_set.exclude(
            pk__in=line_pks
            #position__in=positions_received
        ).delete()

        for i, line_data in enumerate(lines_data,start=1):
            material_id = line_data.get('id_material')
            quantity = line_data.get('quantity')
            unit_price = line_data.get('price')
            position = line_data.get('position',i)
            line_pk = line_data.get("line_pk")

            try:
                material_obj = Material.objects.get(id_material=material_id)
                currency_obj = supplier.currency
            except Exception as e:
                raise ValueError(f"Error en línea {i}: {str(e)}")

            line_po_id = f"{next_po_id}-{str(line_data.get('position', i)).zfill(3)}"

            #LinesPurchaseOrder.objects.create(
            #    id_purchase_order_line = line_po_id,
            #    id_purchase_order = purchase_order,
            #    id_material = material_obj,
            #    position = position,
            #    quantity = quantity,
            #    received_quantity = 0,
            #    price = unit_price,
            #    currency_supplier = currency_obj,
            #    created_by = request.user
            #)

            #InventoryMovements.objects.create(
            #    id_inventory_movement = f"INC-{next_po_id}-{i}",
            #    id_material = material_obj,
            #    quantity = quantity,
            #    movement_type = movement_type_inc,
            #    inventory_status = status_incoming,
            #    price = unit_price,
            #    currency = currency_obj,
            #    exchange_rate = exchange_rate_val,
            #    created_by = request.user
            #)
            #line_po = existing_lines.get(position)
            line_po = None

            if line_pk:
                line_po = LinesPurchaseOrder.objects.get(
                    pk=line_pk,
                    id_purchase_order=purchase_order
                )

            if line_po:
                line_po.position = position
                line_po.id_material = material_obj
                line_po.quantity = quantity
                line_po.price = unit_price
                line_po.currency_supplier = currency_obj
                line_po.save()

            else:
                line_po = LinesPurchaseOrder.objects.create(
                    id_purchase_order_line=line_po_id,
                    id_purchase_order=purchase_order,
                    id_material=material_obj,
                    position=position,
                    quantity=quantity,
                    received_quantity=0,
                    price=unit_price,
                    currency_supplier=currency_obj,
                    created_by=request.user
                )

            movement = InventoryMovements.objects.filter(
                purchase_order_line=line_po
            ).first()

            if movement:
                movement.id_material = material_obj
                movement.quantity = quantity
                movement.price = unit_price
                movement.currency = currency_obj
                movement.exchange_rate = exchange_rate_val
                movement.save()
            else:
                apply_inventory_movement(
                    movement_id=f"INC-{next_po_id}-{i}",
                    material=material_obj,
                    quantity=quantity,
                    movement_type=movement_type_inc,
                    inventory_status=status_incoming,
                    price=unit_price,
                    currency=currency_obj,
                    exchange_rate=exchange_rate_val,
                    user=request.user,
                    purchase_order_line=line_po
                )


        response_data = {
            'success': True,
            'id_purchase_order': next_po_id,
            'message': f"Purchase Order {next_po_id} created succesfully.",
            'redirect_url': '/purchases/'
        }
        return JsonResponse(response_data, status=201)

    except ValueError as e:
        return JsonResponse({'error': f'Validation Error: {str(e)}'}, status=400)

    except json.JSONDecodeError:
        return JsonResponse ({'error': 'Invalid JSON format in request body.'}, status=400)

    except Exception as e:
        print(f"CRITICAL ERROR: {e}")
        return JsonResponse({'error': f'An unexpected server error ocurred: {str(e)}'}, status=500)


@login_required
def good_receipt_form(request,po_pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__purchases'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('purchases/purchases_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)

    order_lines = LinesPurchaseOrder.objects.filter(
        id_purchase_order=purchase_order
    ).exclude(
            quantity__lte=models.F('received_quantity')
    ).order_by('position')

    for line in order_lines:
        print(f"Linea {line.id_purchase_order_line}: Cantidad={line.quantity}, Recibido={line.received_quantity}")

    if not order_lines.exists():
        return redirect('purchases:purchase_order_detail', po_pk=po_pk)

    for line in order_lines:
        line.pending_quantity = line.quantity - line.received_quantity

    context = {
        'purchase_order': purchase_order,
        'order_lines': order_lines,
    }

    return render(request, 'purchases/goods_receipt_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
@login_required
def post_goods_receipt(request):

    try:
        data = json.loads(request.body)

        po_pk = data.get('po_pk')
        receipt_date = data.get('receipt_date')
        lines_data = data.get('lines',[])

        if not lines_data:
            return JsonResponse({'Error': 'Al menos se debe recibir 1 cantidad.'}, status=400)

        purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)
        po_exchange_rate = purchase_order.exchange_rate
        next_receipt_id = get_next_id(GoodReceipt, 'id_goods_receipt')

        goods_receipt = GoodReceipt.objects.create(
            id_goods_receipt = next_receipt_id,
            id_purchase_order = purchase_order,
            receipt_date = receipt_date,
            status = get_object_or_404(GoodReceiptStatus, symbol='COMPLETADO'),
            created_by = request.user,
        )

        movement_type_pur = get_object_or_404(MovementType, symbol = 'COM')
        movement_type_adj = get_object_or_404(MovementType, symbol = 'ADJ+')

        total_order_qty = purchase_order.linespurchaseorder_set.aggregate(total=models.Sum('quantity'))['total'] or 0
        total_previously_received = purchase_order.linespurchaseorder_set.aggregate(total=models.Sum('received_quantity'))['total'] or 0
        total_received_in_this_gr = 0

        status_received = get_object_or_404(OrderStatus,symbol='RECIBIDO')
        status_partially_received = get_object_or_404(OrderStatus,symbol='PARCIALMENTE_RECIBIDO')
        status_invoiced = get_object_or_404(OrderStatus,symbol='IMPUTADO')
        status_closed = get_object_or_404(OrderStatus,symbol='CERRADO')

        st_on_hand = get_object_or_404(InventoryStatus, code='ON_HAND')
        st_incoming = get_object_or_404(InventoryStatus, code='INCOMING')
        st_reserved = get_object_or_404(InventoryStatus, code='RESERVED')
        st_outgoing = get_object_or_404(InventoryStatus, code='OUTGOING')

        for i, line_data in enumerate(lines_data, start=1):
            line_pk = line_data['line_pk']
            received_qty = int(line_data['received_quantity'])
            po_line = get_object_or_404(LinesPurchaseOrder, pk=line_pk)

            if received_qty <= 0: continue

            available_to_receive = po_line.quantity - po_line.received_quantity
            if received_qty > available_to_receive:
                raise ValueError(f"Recepcion de la linea {po_line.position}. Orden: {po_line.quantity}, Recibido previamente: {po_line.received_quantity}, Intentando recibir: {received_qty}")

            total_reserved = InventoryMovements.objects.filter(
                id_material=po_line.id_material,
                inventory_status=st_reserved
            ).aggregate(total=Sum('quantity'))['total'] or 0
            qty_for_reserve = min(received_qty, max(0, total_reserved))
            qty_for_stock = received_qty - qty_for_reserve

            main_movement_ref = f"GR-{next_receipt_id}-{i}"

            if qty_for_stock > 0:
                #InventoryMovements.objects.create(
                #    id_inventory_movement=f"{main_movement_ref}-S",
                #    id_material=po_line.id_material,
                #    quantity=qty_for_stock,
                #    movement_type=movement_type_pur,
                #    inventory_status=st_on_hand,
                #    price=po_line.price,
                #    currency=po_line.currency_supplier,
                #    exchange_rate=po_exchange_rate,
                #    created_by=request.user
                #)
                apply_inventory_movement(
                    movement_id=f"{main_movement_ref}-S",
                    material=po_line.id_material,
                    quantity=qty_for_stock,
                    movement_type=movement_type_pur,
                    inventory_status=st_on_hand,
                    price=po_line.price,
                    currency=po_line.currency_supplier,
                    exchange_rate=po_exchange_rate,
                    user=request.user,
                    purchase_order_line=po_line
                )

            if qty_for_reserve > 0:
                #InventoryMovements.objects.create(
                #    id_inventory_movement=f"{main_movement_ref}-R-CLR",
                #    id_material=po_line.id_material,
                #    quantity=-qty_for_reserve,
                #    movement_type=movement_type_pur,
                #    inventory_status=st_reserved,
                #    price=po_line.price,
                #    currency=po_line.currency_supplier,
                #    exchange_rate=po_exchange_rate,
                #    created_by=request.user
                #)
                apply_inventory_movement(
                    movement_id=f"{main_movement_ref}-R-CLR",
                    material=po_line.id_material,
                    quantity=-qty_for_reserve,
                    movement_type=movement_type_pur,
                    inventory_status=st_reserved,
                    price=po_line.price,
                    currency=po_line.currency_supplier,
                    exchange_rate=po_exchange_rate,
                    user=request.user,
                    purchase_order_line=po_line
                )
                #InventoryMovements.objects.create(
                #    id_inventory_movement=f"{main_movement_ref}-R-SET",
                #    id_material=po_line.id_material,
                #    quantity=qty_for_reserve,
                #    movement_type=movement_type_pur,
                #    inventory_status=st_outgoing,
                #    price=po_line.price,
                #    currency=po_line.currency_supplier,
                #    exchange_rate=po_exchange_rate,
                #    created_by=request.user
                #)
                apply_inventory_movement(
                    movement_id=f"{main_movement_ref}-R-SET",
                    material=po_line.id_material,
                    quantity=qty_for_reserve,
                    movement_type=movement_type_pur,
                    inventory_status=st_outgoing,
                    price=po_line.price,
                    currency=po_line.currency_supplier,
                    exchange_rate=po_exchange_rate,
                    user=request.user,
                    purchase_order_line=po_line
                )
            #InventoryMovements.objects.create(
            #    id_inventory_movement=f"ADJ-{next_receipt_id}-{i}",
            #    id_material=po_line.id_material,
            #    quantity=-received_qty,
            #    movement_type=movement_type_adj,
            #    inventory_status=st_incoming,
            #    price=po_line.price,
            #    currency=po_line.currency_supplier,
            #    exchange_rate=po_exchange_rate,
            #    created_by=request.user
            #)
            apply_inventory_movement(
                movement_id=f"ADJ-{next_receipt_id}-{i}",
                material=po_line.id_material,
                quantity=-received_qty,
                movement_type=movement_type_adj,
                inventory_status=st_incoming,
                price=po_line.price,
                currency=po_line.currency_supplier,
                exchange_rate=po_exchange_rate,
                user=request.user,
                purchase_order_line=po_line
            )

            line_gr_id = f"{next_receipt_id}-{str(i).zfill(3)}"
            LinesGoodsReceipt.objects.create(
                id_goods_receipt_line = line_gr_id,
                id_goods_receipt = goods_receipt,
                id_purchase_order_line = po_line,
                id_material = po_line.id_material,
                received_quantity = received_qty,
                inventory_movement_ref = main_movement_ref,
                created_by = request.user,
            )

            po_line.received_quantity += received_qty
            po_line.save()

            total_received_in_this_gr += received_qty

        total_final_received = total_previously_received + total_received_in_this_gr

        current_status_symbol = purchase_order.status.symbol

        if total_final_received >= total_order_qty:
            if current_status_symbol == status_invoiced.symbol:
                purchase_order.status = status_closed
            else:
                purchase_order.status = status_received

        elif total_final_received > 0:
            if current_status_symbol != status_invoiced.symbol:
                purchase_order.status = status_partially_received

        purchase_order.save()

        response_data = {
            'success': True,
            'id_goods_receipt': next_receipt_id,
            'redirect_url': purchase_order.get_absolute_url() if hasattr(purchase_order, 'get_absolute_url') else f'/purchases/{po_pk}/detail/',
        }
        return JsonResponse(response_data, status=201)

    except ValueError as e:
        return JsonResponse({'error': f'Validation Error: {str(e)}'}, status=400)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON format in request body.'}, status=400)
    except Exception as e:
        print(f"CRITICAL ERROR {e}")
        return JsonResponse({'error': f'An unexpected server error ocurred: {str(e)}'}, status=500)

@login_required
@transaction.atomic
def force_close_purchase_order(request, po_pk):
    purchase_order = get_object_or_404(PurchaseOrder, id_purchase_order=po_pk)
    po_exchange_rate = purchase_order.exchange_rate

    status_incoming = get_object_or_404(InventoryStatus, code= 'INCOMING')
    movement_typ_adj = get_object_or_404(MovementType, symbol = 'ADJ+')

    lines = purchase_order.linespurchaseorder_set.all()

    for line in lines:
        pending_qty = line.quantity - line.received_quantity

        if pending_qty > 0:
            InventoryMovements.objects.create(
                id_inventory_movement = f"CLS-{purchase_order.id_purchase_order[:6]}-{line.position}",
                id_material = line.id_material,
                quantity = -pending_qty,
                movement_type = movement_typ_adj,
                inventory_status = status_incoming,
                price = line.price,
                currency = line.currency_supplier,
                exchange_rate = po_exchange_rate,
                created_by = request.user
            )

    purchase_order.status = get_object_or_404(OrderStatus, symbol = 'CERRADO')
    purchase_order.save()

    messages.success(request, f"Orden {purchase_order.id_purchase_order} cerrado y Stock ajustado.")
    return redirect('purchases:purchase_order_list')


@login_required
def purchase_invoice_form(request,po_pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__purchases'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('purchases/purchases_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)

    if purchase_order.status.symbol in ['CLOSED', 'INVOICED']:
        messages.warning(request, f"The purchase order {po_pk} is already invoiced or closed. It's not possible to create new invoice")
        return redirect('purchases:purchase_order_detail', po_pk=po_pk)

    order_lines = LinesPurchaseOrder.objects.filter(id_purchase_order=purchase_order)

    currency = purchase_order.id_supplier.currency

    for line in order_lines:
        line.quantity_to_invoice = line.quantity
        line.line_total = line.quantity_to_invoice * line.price

    context = {
        'purchase_order': purchase_order,
        'order_lines': order_lines,
        'currency': currency,
        'total_order_amount': sum(l.line_total for l in order_lines)
    }

    return render(request, 'purchases/purchase_invoice_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
@login_required
def post_purchase_invoice(request):

    try:
        data = json.loads(request.body)
        po_pk = data.get('po_pk')
        invoice_date = data.get('invoice_date')
        lines_data = data.get('lines',[])

        if not lines_data or not invoice_date:
            return JsonResponse({'error': 'Lineas o Fecha Faltantes.'}, status=400)

        purchase_order = get_object_or_404(PurchaseOrder, pk=po_pk)

        if purchase_order.status.symbol in ['CERRADO', 'IMPUTADO']:
            messages.warning(request, f"La orden de compra {po_pk} ya fue imputada a la cuenta corriente o cerrada. No es posible crear una nueva imputacion.")
            return redirect('purchases:purchase_order_detail', pk=po_pk)

        supplier = purchase_order.id_supplier

        next_invoice_id = get_next_id(PurchaseInvoice, 'id_invoice')

        total_amount = 0
        invoiced_lines = []
        for i, line_data in enumerate(lines_data, start=1):
            po_line = get_object_or_404(LinesPurchaseOrder, pk=line_data['line_pk'])
            qty_to_invoice = int(line_data['quantity_to_invoice'])

            if qty_to_invoice <= 0: continue

            line_total = qty_to_invoice * po_line.price
            total_amount += line_total

            line_invoice_id = f"{next_invoice_id}-{str(i).zfill(3)}"
            invoice_line = LinesPurchaseInvoice(
                id_invoice_line = line_invoice_id,
                id_purchase_order_line = po_line,
                price = po_line.price,
                quantity = qty_to_invoice,
                currency_invoice_line = purchase_order.id_supplier.currency,
                created_by = request.user,
            )
            invoiced_lines.append(invoice_line)

        if total_amount == 0:
            return JsonResponse({'error': 'El monto total es cero. Validar cantidades.'}, status=400)

        purchase_invoice = PurchaseInvoice.objects.create(
            id_invoice = next_invoice_id,
            id_purchase_order = purchase_order,
            invoice_date = invoice_date,
            total_amount = total_amount,
            currency_invoice = purchase_order.id_supplier.currency,
            created_by = request.user,
        )

        for line in invoiced_lines:
            line.id_purchase_invoice = purchase_invoice
            line.save()

        try:
            purchases_account = get_object_or_404(AccountAccount, code='1200')
            supplier_account = get_object_or_404(AccountAccount, code='2000')

        except Exception as e:
            raise ValueError(f"Accounting: Accounts requiered not found. Error: {e}")

        group_id = purchase_invoice.id_invoice

        Journal.objects.create(
            id_journal = f"PINV-{group_id}-D1",
            group_journal = group_id,
            reference = f"PURCHASE INV - {group_id}",
            id_account = purchases_account,
            credit = 0.0,
            debit = total_amount,
            currency = purchase_order.id_supplier.currency,
            created_by = request.user,
        )

        Journal.objects.create(
            id_journal = f"PINV-{group_id}-C1",
            group_journal = group_id,
            reference = f"PURCHASE INV - {group_id}",
            id_account = supplier_account,
            credit = total_amount,
            debit = 0.0,
            currency = purchase_order.id_supplier.currency,
            created_by = request.user,
        )

        status_received = get_object_or_404(OrderStatus, symbol='RECIBIDO')
        status_closed = get_object_or_404(OrderStatus, symbol='CERRADO')
        status_invoiced = get_object_or_404(OrderStatus, symbol='IMPUTADO')

        if purchase_order.status.symbol == status_received.symbol:
            purchase_order.status = status_closed
        else:
            purchase_order.status = status_invoiced

        purchase_order.save()

        response_data = {
            'success': True,
            'id_invoice': next_invoice_id,
            'redirect_url': purchase_order.get_absolute_url() if hasattr(purchase_order, 'get_absolute_url') else f'/purchases/{po_pk}/detail/',
        }
        return JsonResponse(response_data, status=200)

    except ValueError as e:
        return JsonResponse({'error': f'Validation Error: {str(e)}'}, status=400)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON format in request body.'}, status=400)
    except Exception as e:
        print(f"CRITICAL ERROR {e}")
        return JsonResponse({'error': f'An unexpected server error ocurred: {str(e)}'}, status=500)

