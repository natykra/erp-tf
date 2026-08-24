import json
import csv
import os
from datetime import date
from decimal import Decimal

from django.conf import settings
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
from datetime import timedelta
from django.utils import timezone

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader

from .models import(
    SaleStatus, SaleOrder, LinesSaleOrder,
    SaleDelivery, SaleSentStatus, LinesSalesDelivery,
    ShippingMethod, TaxCondition, SaleInvoice, LinesSaleInovice
    )

from inventory.services import apply_inventory_movement
from inventory.models import Stock
from customers.models import Customer, Seller
from materials.models import Material, Linea
from core.models import Currency, Country
from users.models import UserRole
from inventory.models import MovementType, InventoryMovements, Stock, InventoryStatus
from inventory.utils import get_current_wac
from accounting.models import AccountAccount, Journal

@login_required
def sale_order_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__sales'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('dashboard')

    sale_orders_list = SaleOrder.objects.select_related('id_customer', 'created_by', 'status', 'id_seller').all().order_by('-id_sale_order')

    id_sale_order = request.GET.get('id_sale_order')
    customer_id = request.GET.get('id_customer__id_customer')
    legal_name = request.GET.get('id_customer__legal_name')
    state_province = request.GET.get('id_customer__state_province')
    seller_name = request.GET.get('id_seller__name')
    status_symbol = request.GET.get('status__symbol')

    if id_sale_order:
        sale_orders_list = sale_orders_list.filter(id_sale_order__icontains=id_sale_order)
    if customer_id:
        sale_orders_list = sale_orders_list.filter(id_customer__id_customer__icontains=customer_id)
    if legal_name:
        sale_orders_list = sale_orders_list.filter(id_customer__legal_name__icontains=legal_name)
    if state_province:
        sale_orders_list = sale_orders_list.filter(id_customer__state_province__icontains=state_province)
    if seller_name:
        sale_orders_list = sale_orders_list.filter(id_seller__name=seller_name)
    if status_symbol:
        sale_orders_list = sale_orders_list.filter(status__symbol=status_symbol)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="sale_orders.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID SO', 'Customer ID', 'Legal Name','State/Province','Seller', 'Delivery Date', 'Issue Date','Created By', 'Created At'])

        for so in sale_orders_list:
            writer.writerow([
                so.id_sale_order,
                so.id_customer.id_customer,
                so.id_customer.legal_name,
                so.id_customer.state_province,
                so.id_seller.name,
                so.delivery_date,
                so.issue_date.strftime('%Y-%m-%d'),
                so.status.symbol,
                so.status.name,
                so.created_by.username if so.created_by else 'N/A',
                so.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response

    paginator = Paginator(sale_orders_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    all_statuses_so = SaleStatus.objects.all().order_by('symbol')
    all_customers_so = Customer.objects.exclude(legal_name__isnull=True).exclude(legal_name="").order_by('legal_name')
    all_seller_so = Seller.objects.all().order_by('name')

    context = {
        'page_obj': page_obj,
        'all_statuses_so': all_statuses_so,
        'all_customers_so': all_customers_so,
        'all_seller_so': all_seller_so,
        'permissions': {'sale_orders': max_permission}
    }

    return render(request, 'sales/sale_order_list.html', context)

def get_customer_details(request,customer_id):

    customer = get_object_or_404(Customer, id_customer=customer_id)

    data = {
        'id_customer': customer.id_customer,
        'legal_name': customer.legal_name,
        'state_province': customer.state_province,
        'currency_id': customer.currency.id,
        'currency_symbol': customer.currency.symbol if customer.currency else "N/A",
        'seller_id': customer.seller.pk if customer.seller else None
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

def get_material_cost(request, material_id):
    material = get_object_or_404(Material, pk=material_id)

    return JsonResponse({
        "cost": float(get_current_wac(material))
    })

def get_materials_by_linea(request):
    linea_id = request.GET.get('linea_id')
    materials = Material.objects.filter(linea_id=linea_id, status__name='Activo',)

    data = []
    st_on_hand = InventoryStatus.objects.filter(code='ON_HAND').first()
    st_incoming = InventoryStatus.objects.filter(code='INCOMING').first()

    for m in materials:

        qty_available_oh = InventoryMovements.objects.filter(
            id_material=m,
            inventory_status=st_on_hand
            ).aggregate(total=Sum('quantity'))['total'] or 0

        qty_available_inc = InventoryMovements.objects.filter(
            id_material=m,
            inventory_status=st_incoming
            ).aggregate(total=Sum('quantity'))['total'] or 0

        if qty_available_oh > 0 or qty_available_inc > 0:
            data.append({
                'id': m.id_material,
                'name': m.name,
                'stock': float(qty_available_oh),
                'incoming': float(qty_available_inc),
            })

    return JsonResponse(data, safe=False)

def get_next_id(model_class, field_name):
    result = model_class.objects.annotate(
        id_int = Cast(field_name, IntegerField())
    ).aggregate(max_val=Max('id_int'))

    last_id = result.get('max_val')
    next_number = (last_id + 1) if last_id is not None else 1
    return str(next_number).zfill(10)

def check_customer_credit(customer, new_order_amount):
    if not customer.has_credit_line:
        return False, "El cliente no tiene cuenta corriente"

    balance_today = customer.current_balance
    if(balance_today + new_order_amount) > customer.max_credit_amount:
        return False, f"Limite superado. Saldo: {balance_today:.2f}, Limite: {customer.max_credit_amount:.2f}"

    return True, "Credito OK"

@login_required
def sale_order_form(request, pk=None):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__sales'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('sales/sale_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    sale_order = None
    is_edit = 'edit' in request.path
    is_detail = 'detail' in request.path and not is_edit

    if pk:
        sale_order = get_object_or_404(
            SaleOrder.objects.select_related('id_customer__currency'),
            pk=pk
        )

    context = {
        'sale_order': sale_order,
        'is_edit': is_edit,
        'is_detail': is_detail,
        'all_customer': Customer.objects.filter(status__name='Activo').order_by('legal_name'),
        'all_seller': Seller.objects.all(),
        'all_shipping_method': ShippingMethod.objects.all(),
        'all_currencies': Currency.objects.all(),
        'all_tax_conditions': TaxCondition.objects.all(),
        'all_lineas': Linea.objects.all(),
    }

    return render(request, 'sales/sale_order_form.html', context)


@csrf_exempt
@require_POST
@transaction.atomic
def save_sale_order(request):
    try:
        data = json.loads(request.body)

        so_pk = data.get('sale_order_pk')
        customer_id = data.get('id_customer')
        seller_id = data.get('id_seller')
        delivery_date = data.get('delivery_date')
        exchange_rate = data.get('exchange_rate') or 1
        shipping_id = data.get('shipping_method')
        lines_data = data.get('lines',[])

        if not customer_id or not delivery_date:
            return JsonResponse({'error ':'Faltan campos obligatorios'}, status=400)

        if not lines_data:
            return JsonResponse({'error': 'La orden debte tener al menos una línea'}, status=400)

        customer = get_object_or_404(Customer,id_customer=customer_id)
        status_confirmado = get_object_or_404(SaleStatus, symbol='CONFIRMADO')

        st_on_hand = get_object_or_404(InventoryStatus, code='ON_HAND')
        st_incoming = get_object_or_404(InventoryStatus, code='INCOMING')
        st_outgoing = get_object_or_404(InventoryStatus, code='OUTGOING')
        st_reserved = get_object_or_404(InventoryStatus, code='RESERVED')
        mov_vta = get_object_or_404(MovementType, symbol='VTA')

        if so_pk:
            sale_order = get_object_or_404(SaleOrder, pk=so_pk)

            sale_order.id_customer = customer
            sale_order.id_seller_id = seller_id
            sale_order.delivery_date = delivery_date
            sale_order.exchange_rate = exchange_rate
            sale_order.shipping_method_id = shipping_id
            sale_order.status = status_confirmado
            sale_order.save()

            next_so_id = sale_order.id_sale_order

            LinesSaleOrder.objects.filter(id_sale_order=sale_order).delete()
            InventoryMovements.objects.filter(id_inventory_movement__icontains=next_so_id).delete()

        else:

            limite = timezone.now() - timedelta(seconds=10)

            venta_reciente = SaleOrder.objects.filter(
                id_customer=customer,
                created_by=request.user,
                created_at__gte=limite,
            ).order_by("-created_at").first()

            if venta_reciente:
                return JsonResponse(
                    {
                        "error": (
                            f"La venta {venta_reciente.id_sale_order} fue creada hace unos segundos. "
                            "Si necesitás registrar otra venta para el mismo cliente, esperá unos segundos e intentá nuevamente."
                        )
                    },
                    status=400,
                )


            next_so_id = get_next_id(SaleOrder, 'id_sale_order')

            sale_order = SaleOrder.objects.create(
                id_sale_order = next_so_id,
                id_customer = customer,
                id_seller_id = seller_id,
                delivery_date = delivery_date,
                exchange_rate = exchange_rate,
                shipping_method_id = shipping_id,
                status = status_confirmado,
                created_by = request.user,
            )


        for i, line in enumerate(lines_data,start=1):

            material_id = line.get('id_material')
            quantity = line.get('quantity')
            currency_id = line.get('currency')
            tax_id = line.get('tax')

            if not material_id or not quantity:
                return JsonResponse({'error': f'Linea {i} incompleta'}, status=400)

            material = get_object_or_404(Material, pk=material_id)
            currency = get_object_or_404(Currency, pk=currency_id)
            tax = get_object_or_404(TaxCondition, pk=tax_id)

            qty = int(quantity)
            price = float(line.get('price') or 0)
            line_subtotal_orig = qty * price

            customer_currency = customer.currency
            line_currency = currency

            converted_price = price
            if customer_currency.symbol == 'ARS' and line_currency.symbol == 'USD':
                converted_price = price * Decimal(str(exchange_rate))
            elif customer_currency.symbol == 'USD' and line_currency.symbol == 'ARS':
                converted_price = price / Decimal(str(exchange_rate))

            cost = get_current_wac(material)

            sale_order_line = LinesSaleOrder.objects.create(
                id_sale_order_line = f"{next_so_id}-{str(i).zfill(3)}",
                id_sale_order = sale_order,
                id_material = material,
                position = i,
                quantity = qty,
                price = price,
                currency = currency,
                tax_condition = tax,
                cost_usd=cost,
                created_by = request.user
            )

            #stock_fisico = InventoryMovements.objects.filter(
            #    id_material=material,
            #    inventory_status=st_on_hand
            #).aggregate(total=Sum('quantity'))['total'] or 0

            stock_fisico = Stock.objects.filter(
                id_material=material,
                inventory_status=st_on_hand
            ).order_by('-date').values_list(
                'quantity',
                flat=True
            ).first() or 0

            qty_from_stock = min(qty, max(0, stock_fisico))
            qty_to_reserve = qty - qty_from_stock

            def create_movement(code, quantity, status):
                #InventoryMovements.objects.create(
                apply_inventory_movement(
                    movement_id=code,
                    #id_inventory_movement=code,
                    #id_material=material,
                    material=material,
                    quantity=quantity,
                    movement_type=mov_vta,
                    inventory_status=status,
                    price=get_current_wac(material),
                    currency = currency,
                    sale_order_line=sale_order_line,
                    #created_by=request.user
                    user=request.user
                )

            #if qty_from_stock > 0:
            #    create_movement(f"VTA-OH-{next_so_id}-{i}", -qty_from_stock, st_on_hand)
            #    create_movement(f"VTA-OUT-{next_so_id}-{i}", qty_from_stock, st_outgoing)

            #if qty_to_reserve > 0:
            #    create_movement(f"VTA-INC-{next_so_id}-{i}-R", -qty_to_reserve, st_incoming)
            #    create_movement(f"VTA-RES-{next_so_id}-{i}-R", qty_to_reserve, st_reserved)

            if qty_from_stock > 0:
                create_movement(
                    f"VTA-OH-{next_so_id}-{i}",
                    -qty_from_stock,
                    st_on_hand
                )

                create_movement(
                    f"VTA-OUT-{next_so_id}-{i}",
                    qty_from_stock,
                st_outgoing
                )

            if qty_to_reserve > 0:
                #create_movement(
                #    f"VTA-INC-{next_so_id}-{i}",
                #    -qty_to_reserve,
                #    st_incoming
                #)

                create_movement(
                    f"VTA-RES-{next_so_id}-{i}-INC",
                    qty_to_reserve,
                    st_reserved
                )


        return JsonResponse({
            'success': True,
            'id_sale_order': next_so_id,
            'message': f"Sale Order {next_so_id} creada correctamente.",
            'redirect_url': '/sales/'
        }, status=201)

    except json.JSONDecodeError:
        return JsonResponse ({'error': 'JSON invalido.'}, status=400)

    except Exception as e:
        print(f"CRITICAL ERROR: {e}")
        return JsonResponse({'error': f'Error interno: {str(e)}'}, status=500)

@login_required
def sale_order_detail(request,pk):

    sale_order = get_object_or_404(
        SaleOrder.objects.select_related(
            'id_customer', 'id_seller', 'status', 'shipping_method'),
        pk=pk
    )

    order_lines = sale_order.lines.all().order_by('position')

    subtotal = 0
    total_iva = 0
    exch = Decimal(str(sale_order.exchange_rate))

    for line in order_lines:
        line_import_orig = line.quantity * line.price

        if sale_order.id_customer.currency.symbol == 'ARS' and line.currency.symbol == 'USD':
            line_import_converted = line_import_orig * exch
        elif sale_order.id_customer.currency.symbol == 'USD' and line.currency.symbol == 'ARS':
            line_import_converted = line_import_orig / exch
        else:
            line_import_converted = line_import_orig
        subtotal += line_import_converted
        total_iva += (line_import_converted * line.tax_condition.value)

    context = {
        'sale_order': sale_order,
        'currency_symbol': sale_order.id_customer.currency.symbol,
        'order_lines': order_lines,
        'subtotal': subtotal,
        'total_iva': total_iva,
        'total_final': subtotal + total_iva,
        'is_detail': True,
        'is_edit': False,
        'all_customer': Customer.objects.all().order_by('legal_name'),
        'all_seller': Seller.objects.all().order_by('name'),
        'all_shipping_method': ShippingMethod.objects.all(),
        'all_currencies': Currency.objects.all(),
        'all_tax_conditions': TaxCondition.objects.all(),
        'all_lineas': Linea.objects.all(),
    }

    return render(request, 'sales/sale_order_form.html', context)

@login_required
def sale_order_edit(request,pk):

    sale_order = get_object_or_404(
        SaleOrder.objects.select_related('id_customer', 'status')
        .prefetch_related('lines__id_material'),
        pk=pk
    )

    order_lines = []
    for line in sale_order.lines.all():
        order_lines.append({
            "lineaId": line.id_material.linea.pk,
            "materialId": line.id_material.pk,
            "taxId": line.tax_condition.pk,
            "currencyId": line.currency.pk,
            "quantity": line.quantity,
            "unitPrice": float(line.price) # Convertimos Decimal a float para JSON
        })

    context = {
        'sale_order': sale_order,
        'order_lines': order_lines,
        'is_detail': False,
        'is_edit': True,
        'all_customer': Customer.objects.all().order_by('legal_name'),
        'all_seller': Seller.objects.all().order_by('name'),
        'all_shipping_method': ShippingMethod.objects.all(),
        'all_currencies':Currency.objects.all(),
        'all_tax_conditions': TaxCondition.objects.all(),
        'all_lineas': Linea.objects.all(),

    }

    return render(request, 'sales/sale_order_form.html', context)


@login_required
def sale_delivery_form(request,so_pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__sales'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('sales/sale_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    sale_order = get_object_or_404(SaleOrder, pk=so_pk)

    #order_lines = sale_order.lines.all().exclude(
    #    quantity__lte=models.F('sent_quantity')
    #    ).order_by('position')
    order_lines = sale_order.lines.all().order_by('position')

    if not order_lines.exists():
        return redirect('sales:sale_order_detail', pk=so_pk)

    for line in order_lines:
        pending_by_order = line.quantity - line.sent_quantity

        all_stock = Stock.objects.filter(
            id_material=line.id_material
        ).values(
            'inventory_status__code',
            'quantity',
            'date'
        )

        #current_stock_record = Stock.objects.filter(
        #    id_material=line.id_material,
        #    inventory_status__code='OUTGOING'
        #).aggregate(total=models.Sum('quantity'))['total'] or 0
#        current_stock_record = InventoryMovements.objects.filter(
#            id_material=line.id_material,
#            inventory_status__code='OUTGOING'
#        ).aggregate(
#            total=models.Sum('quantity')
#        )['total'] or 0
        current_stock_record = Stock.objects.filter(
            id_material=line.id_material,
            inventory_status__code='ON_HAND'
        ).order_by('-date').values_list(
            'quantity',
            flat=True
        ).first() or 0

        print(
           "STOCK MATERIAL",
            line.id_material.id_material,
            list(all_stock)
        )

        print(
            line.id_material.id_material,
            "pendiente:", pending_by_order,
            "stock:", current_stock_record
        )

        line.max_dispatch = max(0, min(pending_by_order, current_stock_record))
        line.pending_quantity = pending_by_order
        line.current_stock = current_stock_record

    context = {
        'sale_order': sale_order,
        'order_lines': order_lines,
    }

    return render(request, 'sales/sent_delivery_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
@login_required
def post_sales_delivery(request):

    try:
        data = json.loads(request.body)

        so_pk = data.get('so_pk')
        delivery_date = data.get('delivery_date')
        lines_data = data.get('lines',[])

        if not lines_data:
            return JsonResponse({'Error': 'Al menos se debe enviar 1 cantidad.'}, status=400)

        sale_order = get_object_or_404(SaleOrder, pk=so_pk)

        next_delivery_id = get_next_id(SaleDelivery, 'id_sales_delivery')

        sale_delivery = SaleDelivery.objects.create(
            id_sales_delivery = next_delivery_id,
            id_sale_order = sale_order,
            delivery_date = delivery_date,
            status = get_object_or_404(SaleSentStatus, symbol='ENVIADO'),
            created_by = request.user,
        )

        movement_type_sell = get_object_or_404(MovementType, symbol = 'VTA')

        total_order_qty = sale_order.lines.aggregate(total=models.Sum('quantity'))['total'] or 0
        total_previously_sent = sale_order.lines.aggregate(total=models.Sum('sent_quantity'))['total'] or 0
        total_sent_in_this_sd = 0

        status_sent = get_object_or_404(SaleStatus,symbol='ENVIADO')
        status_partially_sent = get_object_or_404(SaleStatus,symbol='PARCIALMENTE_ENVIADO')
        status_invoiced = get_object_or_404(SaleStatus,symbol='IMPUTADO')
        status_closed = get_object_or_404(SaleStatus,symbol='CERRADO')

        print(lines_data)

        for i, line_data in enumerate(lines_data, start=1):

            line_pk = line_data['line_pk']
            sent_qty = int(line_data['sent_quantity'])

            so_line = get_object_or_404(LinesSaleOrder, pk=line_pk)

            print(
               "LINEA",
                i,
                so_line.id_material.id_material,
                "ENVIAR:",
                sent_qty
            )

            if sent_qty <= 0:
                continue

            available_to_send = so_line.quantity - so_line.sent_quantity
            if sent_qty > available_to_send:
                raise ValueError(f"Recepcion de la linea {so_line.position}. Orden: {so_line.quantity}, Enviado previamente: {so_line.sent_quantity}, Intentando enviar: {sent_qty}")

            cost = get_current_wac(so_line.id_material)
            status_outgoing = get_object_or_404(InventoryStatus, code='OUTGOING')
#            inventory_movement = InventoryMovements.objects.create(
#                id_inventory_movement = f"DSP-CLR-{next_delivery_id}-{i}",
#                id_material = so_line.id_material,
#                quantity = -sent_qty,
#                movement_type = movement_type_sell,
#                inventory_status = status_outgoing,
#                price = get_current_wac(so_line.id_material),
#                currency = so_line.currency,
#                created_by = request.user
#            )
            print(
               "DESCONTANDO OUTGOING",
                so_line.id_material.id_material,
                sent_qty
            )

            print(
                "DESPACHO",
                so_line.id_material.id_material,
                "Enviar:", sent_qty,
                "Pendiente:", so_line.quantity - so_line.sent_quantity,
            )
            inventory_movement = apply_inventory_movement(
                movement_id=f"DSP-CLR-{next_delivery_id}-{i}",
                material=so_line.id_material,
                quantity=-sent_qty,
                movement_type=movement_type_sell,
                inventory_status=status_outgoing,
                price=cost,
#                price=get_current_wac(so_line.id_material),
                currency=so_line.currency,
                sale_order_line=so_line,
                user=request.user
            )
            status_delivered = get_object_or_404(InventoryStatus, code='DELIVERED')
            movement_type_adj = get_object_or_404(MovementType, symbol='ADJ-')

#            InventoryMovements.objects.create(
#                id_inventory_movement = f"ADJ-DEL-{next_delivery_id}-{i}",
#                id_material = so_line.id_material,
#                quantity = sent_qty,
#                movement_type = movement_type_adj,
#                inventory_status = status_delivered,
#                price = get_current_wac(so_line.id_material),
#                currency = so_line.currency,
#                created_by = request.user
#            )

            apply_inventory_movement(
               movement_id=f"ADJ-DEL-{next_delivery_id}-{i}",
                material=so_line.id_material,
                quantity=sent_qty,
                movement_type=movement_type_adj,
                inventory_status=status_delivered,
                price=cost,
#                price=get_current_wac(so_line.id_material),
                currency=so_line.currency,
                sale_order_line=so_line,
                user=request.user
            )

            line_gr_id = f"{next_delivery_id}-{str(i).zfill(3)}"
            LinesSalesDelivery.objects.create(
                id_sales_delivery_line = line_gr_id,
                id_sales_delivery = sale_delivery,
                id_sales_order_line = so_line,
                id_material = so_line.id_material,
                sent_quantity = sent_qty,
                inventory_movement_ref = inventory_movement.id_inventory_movement,
                created_by = request.user,
            )

            so_line.sent_quantity += sent_qty
            so_line.save()

            total_sent_in_this_sd += sent_qty

        total_final_sent = total_previously_sent + total_sent_in_this_sd
        current_status_symbol = sale_order.status.symbol

        if total_final_sent >= total_order_qty:
            if current_status_symbol == status_invoiced.symbol:
                sale_order.status = status_closed
            else:
                sale_order.status = status_sent

        elif total_final_sent > 0:
            if current_status_symbol != status_invoiced.symbol:
                sale_order.status = status_partially_sent

        sale_order.save()

        response_data = {
            'success': True,
            'id_sales_delivery': next_delivery_id,
            'redirect_url': sale_order.get_absolute_url() if hasattr(sale_order, 'get_absolute_url') else f'/sales/{so_pk}/detail/',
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
def sale_inovice_form(request,so_pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__sales'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('sales/sale_order_list')
    if max_permission == 0:
        return redirect('dashboard')

    sale_order = get_object_or_404(SaleOrder, pk=so_pk)

    if sale_order.status.symbol in ['CERRADO', 'IMPUTADO']:
        messages.warning(request, f"La venta {so_pk} ya se encuentra cerrado o imputada.")
        return redirect('sales:sale_order_detail', pk=so_pk)

    order_lines_qs = LinesSaleOrder.objects.filter(id_sale_order=sale_order).order_by('position')

    subtotal = 0
    total_iva = 0

    currency = sale_order.id_customer.currency

    for line in order_lines_qs:
        line.quantity_to_invoice = line.quantity
        line_import = line.quantity_to_invoice * line.price
        subtotal += line_import
        total_iva += (line_import * line.tax_condition.value)

    context = {
        'sale_order': sale_order,
        'order_lines': order_lines_qs,
        'subtotal': subtotal,
        'total_iva': total_iva,
        'currency': currency,
        'total_order_amount': subtotal + total_iva
    }

    return render(request, 'sales/sale_invoice_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
@login_required
def post_sale_invoice(request):

    try:
        data = json.loads(request.body)
        so_pk = data.get('so_pk')
        invoice_date = data.get('invoice_date')
        lines_data = data.get('lines',[])

        if not lines_data or not invoice_date:
            return JsonResponse({'error': 'Lineas o Fecha Faltantes.'}, status=400)

        sale_order = get_object_or_404(SaleOrder, pk=so_pk)

        if sale_order.status.symbol in ['CERRADO', 'IMPUTADO']:
            messages.warning(request, f"La orden de compra {so_pk} ya fue imputada a la cuenta corriente o cerrada. No es posible crear una nueva imputacion.")
            return redirect('sales:sale_order_detail', pk=so_pk)

        customer = sale_order.id_customer

        next_invoice_id = get_next_id(SaleInvoice, 'id_invoice')

        total_amount = 0
        invoiced_lines = []
        for i, line_data in enumerate(lines_data, start=1):
            so_line = get_object_or_404(LinesSaleOrder, pk=line_data['line_pk'])
            qty_to_invoice = int(line_data['quantity_to_invoice'])

            if qty_to_invoice <= 0: continue

            line_total = qty_to_invoice * so_line.price
            total_amount += line_total

            line_invoice_id = f"{next_invoice_id}-{str(i).zfill(3)}"
            invoice_line = LinesSaleInovice(
                id_invoice_line = line_invoice_id,
                id_sale_order_line = so_line,
                price = so_line.price,
                quantity = qty_to_invoice,
                currency_invoice_line = sale_order.id_customer.currency,
                created_by = request.user,
            )
            invoiced_lines.append(invoice_line)

        if total_amount == 0:
            return JsonResponse({'error': 'El monto total es cero. Validar cantidades.'}, status=400)

        sale_invoice = SaleInvoice.objects.create(
            id_invoice = next_invoice_id,
            id_sale_order = sale_order,
            invoice_date = invoice_date,
            total_amount = total_amount,
            currency_invoice = sale_order.id_customer.currency,
            created_by = request.user,
        )

        for line in invoiced_lines:
            line.id_sale_invoice = sale_invoice
            line.save()

        try:
            sale_account = get_object_or_404(AccountAccount, code='1200')
            customer_account = get_object_or_404(AccountAccount, code='1100')

        except Exception as e:
            raise ValueError(f"Accounting: Accounts requiered not found. Error: {e}")

        group_id = sale_invoice.id_invoice

        Journal.objects.create(
            id_journal = f"SINV-{group_id}-C1",
            group_journal = group_id,
            reference = f"SALE INV - {group_id}",
            id_account = sale_account,
            credit = total_amount,
            debit = 0.0,
            currency = sale_order.id_customer.currency,
            created_by = request.user,
        )

        Journal.objects.create(
            id_journal = f"SINV-{group_id}-D1",
            group_journal = group_id,
            reference = f"SALE INV - {group_id}",
            id_account = customer_account,
            credit = 0.0,
            debit = total_amount,
            currency = sale_order.id_customer.currency,
            created_by = request.user,
        )

        status_received = get_object_or_404(SaleStatus, symbol='ENVIADO')
        status_closed = get_object_or_404(SaleStatus, symbol='CERRADO')
        status_invoiced = get_object_or_404(SaleStatus, symbol='IMPUTADO')

        if sale_order.status.symbol == status_received.symbol:
            sale_order.status = status_closed
        else:
            sale_order.status = status_invoiced

        sale_order.save()

        response_data = {
            'success': True,
            'id_invoice': next_invoice_id,
            'redirect_url': sale_order.get_absolute_url() if hasattr(sale_order, 'get_absolute_url') else f'/sales/{so_pk}/detail/',
        }
        return JsonResponse(response_data, status=200)

    except ValueError as e:
        return JsonResponse({'error': f'Validation Error: {str(e)}'}, status=400)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON format in request body.'}, status=400)
    except Exception as e:
        print(f"CRITICAL ERROR {e}")
        return JsonResponse({'error': f'An unexpected server error ocurred: {str(e)}'}, status=500)

@login_required
def sale_status_report(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_p=models.Max('role__sales'))['max_p'] or 0
    if max_permission == 0:
        return redirect('dashboard')

    seller_id = request.GET.get('seller')

    orders = SaleOrder.objects.exclude(status__symbol='CERRADO').select_related(
        'id_customer', 'status', 'id_customer__seller'
    ).prefetch_related('lines').order_by('-issue_date')

    if seller_id:
        orders = orders.filter(id_customer__seller_id=seller_id)

    report_data = []
    for order in orders:
        subtotal = sum(line.quantity * line.price for line in order.lines.all())
        iva = sum((line.quantity * line.price) * line.tax_condition.value for line in order.lines.all())

        report_data.append({
            'order': order,
            'total_amount': subtotal + iva,
            'is_invoiced': order.status.symbol == 'IMPUTADO',
            'is_shipped': order.status.symbol == 'ENVIADO' or order.status.symbol == 'PARCIALMENTE_ENVIADO',
        })

    return render(request, 'sales/sale_status_report.html', {
        'report_data': report_data,
        'sellers': Seller.objects.all(),
        'selected_seller': int(seller_id) if seller_id else None,
        'permissions': {'sales': max_permission}
    })


@login_required
def export_sale_order_pdf(request, order_id):
    order = get_object_or_404(SaleOrder, id=order_id)

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="Orden_{order.id_sale_order}.pdf"'

    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    logo_path = os.path.join(settings.BASE_DIR, 'core', 'static', 'img', 'optica_global.png')

    p.setFillColor(colors.whitesmoke)
    p.rect(1.5 * cm, height - 4.5 * cm, width - 3 * cm, 3.5 * cm, fill=1, stroke=0)
    if os.path.exists(logo_path):
        try:
            img = ImageReader(logo_path)
            p.drawImage(img, 2 * cm, height - 4 * cm, width=4.5 * cm, preserveAspectRatio=True, mask='auto')
        except Exception as e:
            p.setFillColor(colors.red)
            p.setFont("Helvetica", 8)
            p.drawString(2 * cm, height - 2 * cm, f"Error imagen: {str(e)}")

    p.setFillColor(colors.black)
    p.setFont("Helvetica-Bold", 18)
    p.drawString(7 * cm, height - 2.2 * cm, "OPTICA GLOBAL")

    p.setFont("Helvetica", 12)
    p.drawString(7 * cm, height - 2.9 * cm, f"ORDEN DE VENTA #{order.id_sale_order}")

    p.setFont("Helvetica", 10)
    p.drawRightString(width - 2.5 * cm, height - 2.9 * cm, f"Fecha: {order.issue_date.strftime('%d/%m/%Y')}")

    y_cliente = height - 6.5 * cm
    p.setFillColor(colors.whitesmoke)
    p.rect(1.5 * cm, y_cliente - 1.8 * cm, width - 3 * cm, 2.8 * cm, fill=1, stroke=0)

    p.setFillColor(colors.black)
    p.setFont("Helvetica-Bold", 11)
    p.drawString(2 * cm, y_cliente, "Información del Cliente")

    p.setFont("Helvetica", 10)
    p.drawString(2 * cm, y_cliente - 0.8 * cm, f"Nombre: {order.id_customer.legal_name}")
    p.drawString(2 * cm, y_cliente - 1.4 * cm, f"Vendedor: {order.id_seller.name if order.id_seller else 'N/A'}")

    shipping_name = order.shipping_method.name if order.shipping_method else "A convenir"
    p.drawString(12 * cm, y_cliente - 0.8 * cm, f"Forma de Envío: {shipping_name}")

    y_tabla = height - 10 * cm
    p.setFillColor(colors.lightgrey)
    p.rect(1.5 * cm, y_tabla - 0.2 * cm, width - 3 * cm, 0.8 * cm, fill=1, stroke=0)
    p.setFillColor(colors.black)

    p.setFont("Helvetica-Bold", 10)
    p.drawString(2 * cm, y_tabla, "Producto (Línea + Material)")
    p.drawString(10 * cm, y_tabla, "Cant.")
    p.drawString(13 * cm, y_tabla, "Precio Unit.")
    p.drawString(16 * cm, y_tabla, "Subtotal")

    y = y_tabla - 0.8 * cm
    p.setFont("Helvetica", 10)

    sub_total = 0
    iva_total = 0
    currency = order.id_customer.currency.symbol if (order.id_customer and order.id_customer.currency) else "$"

    for line in order.lines.all():
        linea = line.id_material.linea.name if (line.id_material and line.id_material.linea) else ""
        nombre_completo = f"{linea} - {line.id_material.name}"

        line_sub = line.quantity * line.price
        tax = line.tax_condition.value if line.tax_condition else 0
        line_iva = line_sub * tax

        sub_total += line_sub
        iva_total += line_iva

        p.drawString(2 * cm, y, f"{nombre_completo[:45]}")
        p.drawString(10 * cm, y, f"{line.quantity}")
        p.drawString(13 * cm, y, f"{currency} {line.price:,.2f}")
        p.drawString(16 * cm, y, f"{currency} {line_sub:,.2f}")

        y -= 0.6 * cm
        if y < 5 * cm:
            p.showPage()
            y = height - 2 * cm

    y_final = y - 1.5 * cm
    p.setFillColor(colors.whitesmoke)
    p.rect(11.5 * cm, y_final - 2 * cm, width - 13 * cm, 2.7 * cm, fill=1, stroke=0)
    p.setFillColor(colors.black)

    p.setLineWidth(0.5)
    p.line(11.5 * cm, y_final + 0.4 * cm, width - 2 * cm, y_final + 0.4 * cm)

    p.setFont("Helvetica", 10)
    p.drawString(12 * cm, y_final, "Subtotal:")
    p.drawRightString(19 * cm, y_final, f"{currency} {sub_total:,.2f}")

    y_final -= 0.6 * cm
    p.drawString(12 * cm, y_final, "IVA:")
    p.drawRightString(19 * cm, y_final, f"{currency} {iva_total:,.2f}")

    y_final -= 0.8 * cm
    p.setFont("Helvetica-Bold", 12)
    p.drawString(12 * cm, y_final, "TOTAL:")
    p.drawRightString(19 * cm, y_final, f"{currency} {(sub_total + iva_total):,.2f}")

    p.showPage()
    p.save()
    return response
