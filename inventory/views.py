import io
import csv
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta

from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.db import transaction, models
from django.db.models import Sum, F, FloatField, Count, OuterRef, Subquery
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.utils import timezone
from django.contrib import messages
from django.db.models.functions import TruncMonth

from accounting.models import AccountAccount, Journal
from purchases.models import Material, Linea
from sales.models import SaleOrder
from core.models import Currency
from users.models import UserRole
from .models import Stock, InventoryMovements, MovementType, InventoryStatus
from .forms import InventoryMovementForm, MANUAL_MOVEMENT_SYMBOLS
from .services import apply_inventory_movement, rebuild_stock_from_movements

def get_pmp_data(current_qty, current_pmp, qty_m, price, rate):
    exchange_rate = Decimal(str(rate)) if rate else Decimal('1.0')
    price_unit_usd = Decimal(str(price)) / exchange_rate
    new_qty = current_qty + qty_m
    total_val = current_qty * current_pmp + qty_m * price_unit_usd
    new_pmp = total_val / new_qty if new_qty > 0 else current_pmp
    return new_qty, new_pmp

def sync_daily_stock_background(start_date=None):
    """Acción del admin: reconstruye Stock (todos los estados) desde los movimientos."""
    return rebuild_stock_from_movements()

def process_bulk_stock(request, mov_type):
    csv_file = request.FILES.get('csv_file')
    try:
        status_on_hand = InventoryStatus.objects.get(code='ON_HAND')
        currency_usd = Currency.objects.get(symbol='USD')
        data_set = csv_file.read().decode('UTF-8')
    except UnicodeDecodeError:
        csv_file.seek(0)
        data_set = csv_file.read().decode('ISO-8859-1')
    except Exception as e:
        messages.error(request, f"Error al leer archivo: {e}")
        return redirect('inventory:create_movement')

    io_string = io.StringIO(data_set)
    reader = csv.DictReader(io_string, delimiter=';')

    if reader.fieldnames:
        reader.fieldnames = [fn.strip().lower().replace('\ufeff', '') for fn in reader.fieldnames]

    successful_records = []
    error_records = []
    total_rows = 0

    with transaction.atomic():
        for i, row in enumerate(reader):
            total_rows += 1
            row_number = i + 2

            clean_row = {str(k).strip(): str(v).strip() for k, v in row.items()}
            mat_id = clean_row.get('id_material', '')

            try:
                mat_id = row.get('id_material', '').strip()
                qty_str = row.get('quantity', '0').strip()
                price_str = row.get('cost_price_usd', '0').strip()

                material = Material.objects.get(id_material=mat_id)
                qty = int(qty_str)
                price = Decimal(price_str.replace(',', '.'))

                apply_inventory_movement(
                    movement_id=f"INI-CSV-{timezone.now().strftime('%y%m%d%H%M')}-{i}",
                    material=material,
                    quantity=qty,
                    movement_type=mov_type,
                    inventory_status=status_on_hand,
                    price=price,
                    currency=currency_usd,
                    user=request.user,
                    description="Carga masiva inicial",
                )

                successful_records.append({'row': row_number, 'data': row})

            except Material.DoesNotExist:
                error_records.append({'row': row_number, 'data': row, 'errors': {'material': f'ID {mat_id} no existe'}})
            except Exception as e:
                error_records.append({'row': row_number, 'data': row, 'errors': {'error': str(e)}})

    return render(request, 'inventory/stock_bulk_report.html', {
        'report_generated': True,
        'total_rows': total_rows,
        'successful_count': len(successful_records),
        'error_count': len(error_records),
        'error_records': error_records,
        'successful_records': successful_records
    })

@login_required
def movement_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__inventory'))['max_permission'] or 0

    if max_permission < 1:
        return redirect('core:dashboard')

    movements = InventoryMovements.objects.all().select_related(
        'id_material', 'movement_type', 'inventory_status'
    ).order_by('-created_at')

    material_id = request.GET.get('id_material')
    type_id = request.GET.get('type')
    status_id = request.GET.get('status')

    if material_id:
        movements = movements.filter(id_material=material_id)
    if type_id:
        movements = movements.filter(movement_type_id=type_id)
    if status_id:
        movements = movements.filter(inventory_status_id=status_id)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='txt/csv')
        response['Content-Disposition'] = 'attachement; filename="inventory_movements.csv"'
        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)
        writer.writerow(['ID','Date','Material','Quantity','Price','Currency','User'])
        for m in movements:
            writer.writerow([
                m.id_inventory_movement,
                m.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                m.id_material.name,
                m.quantity,
                m.movement_type.name,
                m.price,
                m.currency.symbol,
                m.created_by.username if m.created_by else 'N/A'
            ])
        return response

    paginator = Paginator(movements,10)
    context = {
        'page_obj': paginator.get_page(request.GET.get('page')),
        'materials': Material.objects.all().order_by('name'),
        'mov_types': MovementType.objects.all().order_by('name',),
        'statuses': InventoryStatus.objects.all()
    }
    return render(request, 'inventory/movement_list.html', context)

@login_required
def stock_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__inventory'))['max_permission'] or 0

    if max_permission < 1:
        return redirect('core:dashboard')

    date_filter = request.GET.get('date')
    if not date_filter:
        date_filter = timezone.localdate().strftime('%Y-%m-%d')
    material_filter = request.GET.get('id_material', '')
    status_filter = request.GET.get('status', '')

    from django.db.models import OuterRef, Subquery

    latest_stock = Stock.objects.filter(
        id_material=OuterRef('id_material'),
        inventory_status=OuterRef('inventory_status'),
        date__lte=date_filter
    ).order_by('-date').values('id')[:1]
    stocks = Stock.objects.filter(
        id__in=Subquery(latest_stock)
    ).select_related('id_material', 'inventory_status').order_by('id_material__name')

    # Valor del inventario = lo que es físicamente nuestro (ON_HAND + OUTGOING).
    # INCOMING no llegó, RESERVED no existe físicamente y DELIVERED ya salió.
    if status_filter:
        value_codes = set(
            InventoryStatus.objects.filter(pk=status_filter).values_list('code', flat=True)
        )
    else:
        value_codes = {'ON_HAND', 'OUTGOING'}
    total_value_usd = sum(
        s.quantity * s.avg_price_usd for s in stocks if s.inventory_status.code in value_codes
    )

    # (antes había un stocks.filter(date=date_filter) acá que volvia a exigir
    # fecha EXACTA == hoy, pisando la subquery de arriba que ya buscaba
    # correctamente "la ultima foto <= date_filter". Por eso la tabla daba
    # todo en cero: Stock solo tiene filas en los dias que hubo un
    # movimiento real, casi nunca coincide con la fecha de hoy exacta.)

    if request.GET.get('material'): stocks = stocks.filter(id_material_id=request.GET.get('material'))
    status_filter = request.GET.get('status')
    if status_filter:
        stocks = stocks.filter(inventory_status_id=status_filter)
    low_stock_materials = Material.objects.filter(notify_low_stock=True)
    if material_filter:
        stocks = stocks.filter(id_material_id=material_filter)

    chart_labels = []
    chart_values = []
    chart_thresholds = []

    for m in low_stock_materials:
        last_s = Stock.objects.filter(
            id_material=m,
            inventory_status__code='ON_HAND'
            ).order_by('-date').first()

        chart_labels.append(m.id_material)
        chart_values.append(float(last_s.quantity) if last_s else 0)
        chart_thresholds.append(m.min_stock_threshold)

    latest_incoming = Stock.objects.filter(
        id_material=OuterRef('id_material'),
        inventory_status__code='INCOMING',
    ).order_by('-date').values('id')[:1]
    incoming_stock = Stock.objects.filter(
        id__in=Subquery(latest_incoming),
        quantity__gt=0,
    ).select_related('id_material')

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='txt/csv')
        response['Content-Disposition'] = 'attachement; filename="inventory_movements.csv"'
        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)
        writer.writerow(['Date','Id_Material', 'Material','Quantity','WAC USD','Total USD'])
        for s in stocks:
            writer.writerow([
                s.date,
                s.id_material.id_material,
                s.id_material.name,
                s.quantity,
                s.avg_price_usd,
                s.total_value_usd
            ])
        return response

    paginator = Paginator(stocks,10)
    context = {
        'page_obj': paginator.get_page(request.GET.get('page')),
        'material': Material.objects.all().order_by('name'),
        'statuses': InventoryStatus.objects.all(),
        'status_selected': status_filter,
        'material_selected': material_filter,
        'current_date': date_filter,
        'total_value_usd': total_value_usd,
        'chart_labels': chart_labels,
        'chart_values': chart_values,
        'chart_thresholds': chart_thresholds,
        'incoming_stocks': incoming_stock,
    }
    return render(request, 'inventory/stock_list.html', context)

def self_accounting(mov, usd, user):

    acc_map = {'USO_INT': ('1201', 'Uso Interno'), 'PERDIDA': ('1201', 'Dano / Perdida de Inventario')}
    code_dr, ref_text = acc_map[mov.movement_type.symbol]
    value = float(mov.quantity) * float(mov.price)

    entries = [
        (code_dr, value, 0.0, f"{ref_text}: {mov.description[:50]}", "D1"),
        ('1200', 0.0, value, f"Stock Out - {mov.id_inventory_movement}", "C1")
    ]

    for code, db,cr,ref,suffix in entries:
        Journal.objects.create(
            id_journal = f"IM-{mov.id_inventory_movement}-{suffix}",
            group_journal = f"IM-{mov.id_inventory_movement}",
            reference=ref,
            id_account=AccountAccount.objects.get(code=code),
            debit=db, credit=cr, currency=usd, description=mov.description, created_by=user
        )

@login_required
def create_movement(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__inventory'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('core:dashboard')

    if request.method =='POST':
        form = InventoryMovementForm(request.POST, request.FILES)

        mov_type_id = request.POST.get('movement_type')
        #try:
        #    mov_type_obj = MovementType.objects.get(pk=mov_type_id)
        #    is_initial = "INI" in mov_type_obj.symbol.upper() or "INICIAL" in mov_type_obj.name.upper()
        #except:
        #    is_initial = False

        try:
            mov_type_obj = MovementType.objects.get(pk=mov_type_id)
        except (MovementType.DoesNotExist, ValueError, TypeError):
            mov_type_obj = None

        if mov_type_obj is not None and mov_type_obj.symbol not in MANUAL_MOVEMENT_SYMBOLS:
            messages.error(request, f"El tipo de movimiento {mov_type_obj.symbol} no se puede cargar manualmente.")
            return redirect('inventory:create_movement')

        is_initial = mov_type_obj is not None and mov_type_obj.symbol == 'STK_INI'

        if is_initial and request.FILES.get('csv_file'):
            return process_bulk_stock(request, mov_type_obj)

        if form.is_valid():
            try:
                with transaction.atomic():
                    mov = form.save(commit=False)
                    mov.created_by = request.user

                    rate_val = Decimal(request.POST.get('exchange_rate', '1.0'))
                    mov.exchange_rate = rate_val

                    usd_currency = Currency.objects.get(symbol='USD')
                    mov.currency = usd_currency

                    prefix = mov.movement_type.symbol[:2].upper()
                    count = InventoryMovements.objects.filter(movement_type=mov.movement_type).count()
                    mov.id_inventory_movement = f"{prefix}-{(count+1):010d}"

                    types_that_substract = ['VTA', 'PERDIDA', 'USO_INT', 'ADJ-', 'COM_DEV']

                    actual_quantity = (
                        -abs(mov.quantity)
                        if mov.movement_type.symbol in types_that_substract
                        else abs(mov.quantity)
                    )

                    mov = apply_inventory_movement(
                        movement_id=mov.id_inventory_movement,
                        material=mov.id_material,
                        movement_type=mov.movement_type,
                        #inventory_status=mov.inventory_status,
                        inventory_status=InventoryStatus.objects.get(code='ON_HAND'),
                        quantity=actual_quantity,
                        currency=usd_currency,
                        user=request.user,
                        exchange_rate=rate_val,
                    )


                    if mov.movement_type.symbol in ['USO_INT', 'PERDIDA']:
                        self_accounting(mov, usd_currency, request.user)

                    messages.success(request, f"Movimiento {mov.id_inventory_movement} registrado.")
                    return redirect('inventory:movement_list')
            except Exception as e:
                messages.error(request, f"Error: {e}")
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"Error en {field}: {error}")
    else:
        form = InventoryMovementForm()

    return render(request, 'inventory/movement_form.html', {'form': form})

@login_required
def inventory_dashboard(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__inventory'))['max_permission'] or 0

    if max_permission < 1:
        return redirect('core:dashboard')

    try:
        on_hand_status = InventoryStatus.objects.get(code='ON_HAND')
    except InventoryStatus.DoesNotExist:
        on_hand_status = None

    latest_stock_subquery = Stock.objects.filter(
        id_material=OuterRef('pk'),
        inventory_status=on_hand_status
    ).order_by('-date')

    materials_with_stock = Material.objects.annotate(
        last_qty=Subquery(latest_stock_subquery.values('quantity')[:1]),
        last_value=Subquery(latest_stock_subquery.values('total_value_usd')[:1])
    )

    total_qty = materials_with_stock.aggregate(Sum('last_qty'))['last_qty__sum'] or 0
    total_value = materials_with_stock.aggregate(Sum('last_value'))['last_value__sum'] or 0

    low_stock_count = 0
    materials_to_notify = Material.objects.filter(notify_low_stock=True)
    for m in materials_to_notify:
        current_qty = materials_with_stock.filter(pk=m.pk).values_list('last_qty', flat=True).first() or 0
        if current_qty <= m.min_stock_threshold:
            low_stock_count += 1

    sales_activity = {
        'to_pack': SaleOrder.objects.filter(status__symbol='CONFIRMADO').count(),
        'to_ship': SaleOrder.objects.filter(status__symbol='PARCIALMENTE_ENVIADO').count(),
        'to_invoice': SaleOrder.objects.filter(status__symbol='ENVIADO').count(),
    }

    line_distribution = []
    for linea in Linea.objects.all():
        value = materials_with_stock.filter(linea=linea).aggregate(Sum('last_value'))['last_value__sum'] or 0
        if value > 0:
            line_distribution.append({'name': linea.name, 'value': float(value)})

    twelve_months_ago = timezone.now() - timedelta(days=360)
    monthly_sales = SaleOrder.objects.filter(
        status__symbol__in=['ENVIADO', 'CERRADO'],
        delivery_date__gte=twelve_months_ago
    ).annotate(
        month=TruncMonth('delivery_date')
    ).values('month').annotate(
        total_amount=Sum(
            F('lines__quantity') * F('lines__price'),
            output_field=FloatField()
        ),
        total_qty=Count('id', distinct=True)
    ).order_by('month')

    bar_labels = [m['month'].strftime('%b %Y') for m in monthly_sales]
    bar_amounts = [float(m['total_amount']) for m in monthly_sales]
    bar_qtys = [m['total_qty'] for m in monthly_sales]

    context = {
        'total_qty': total_qty,
        'total_value': total_value,
        'low_stock_count': low_stock_count,
        'sales_activity': sales_activity,
        'chart_labels': [d['name'] for d in line_distribution],
        'chart_values': [d['value'] for d in line_distribution],
        'bar_labels': bar_labels,
        'bar_amounts': bar_amounts,
        'bar_qtys': bar_qtys,
    }
    return render(request, 'inventory/inventory_dashboard.html', context)

@login_required
def download_template_stock(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__inventory'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('core:dashboard')

    header_fields = ['id_material', 'quantity', 'cost_price_usd']
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="stock_inicial_template.csv"'
    response.write('\ufeff'.encode('utf-8'))
    writer = csv.writer(response, delimiter=';')
    writer.writerow(header_fields)
    writer.writerow(['ECO-001', '100', '15.50'])
    return response